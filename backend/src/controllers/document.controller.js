import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import { Document } from "../models/document.models.js";
import { IngestJob } from "../models/ingest-job.models.js";
import { Session } from "../models/session.models.js";
import { ingestDocument } from "../services/ingest.service.js";
import axios from "axios";
import { objectStorage } from "../services/object-storage.service.js";
import { createHash, randomUUID } from "node:crypto";
import { ownerTokenFor } from "../utils/vectorTokens.js";
import {
    MAX_FILES, MAX_SESSION_STORAGE_BYTES, validateUploadBytes,
} from "../services/upload-validation.js";

// 🔹 Upload (multi-file)
export const uploadDocument = asyncHandler(async (req, res) => {
    const sessionId = req.params.id;

    // Ownership check using findOne with userId — single query, no separate comparison
    const session = await Session.findOne({ _id: sessionId, userId: req.user._id });
    if (!session) {
        throw new ApiError(403, "Unauthorized session");
    }

    // req.files is an array when upload.array() is used
    if (!req.files || req.files.length === 0) {
        throw new ApiError(400, "No files uploaded");
    }

    if (req.files.length > MAX_FILES) {
        throw new ApiError(413, "Maximum is 25 files per upload");
    }

    // C4: inspect every file before any Document row or vector is created.
    const types = req.files.map(validateUploadBytes);
    const totalBytes = req.files.reduce((sum, f) => sum + f.size, 0);
    const [usage] = await Document.aggregate([
        { $match: { sessionId: session._id } },
        { $group: { _id: null, bytes: { $sum: "$fileSize" } } },
    ]);
    if ((usage?.bytes || 0) + totalBytes > MAX_SESSION_STORAGE_BYTES) {
        throw new ApiError(413, "1 GB session storage quota exceeded");
    }

    // Process each file: ingest → save Document record
    const savedDocs = [];
    const errors = [];

    for (const [i, file] of req.files.entries()) {
        // Create the DB record first; vectors use a random key, never its Mongo ID.
        const doc = await Document.create({
            sessionId,
            userId: req.user._id,
            filename: file.originalname,
            fileType: types[i].fileType,
            fileSize: file.size,
            contentHash: createHash("sha256").update(file.buffer).digest("hex"),
            status: "processing",
            schemaVersion: 2,
        });
        doc.vectorKey = randomUUID();

        try {
            // Run through RAG ingest pipeline
            const ingestion = await ingestDocument({
                fileBuffer: file.buffer,
                filename: file.originalname,
                mimetype: file.mimetype,
                sessionId,
                documentId: doc.vectorKey,
                owner: ownerTokenFor(req.user._id),
            });

            if (ingestion.contentHash !== doc.contentHash) {
                throw new ApiError(502, "Ingested file hash did not match uploaded bytes");
            }
            doc.totalChunks = ingestion.chunks;
            doc.pageCount = ingestion.pageCount;
            doc.status = "ready";
            await doc.save();
            savedDocs.push(doc);

        } catch (err) {
            // Ingest failed — delete the orphaned Document record so the UI
            // doesn't show a file that has no vectors and can't be queried
            await doc.deleteOne();
            errors.push({ filename: file.originalname, error: err.message, status: err.statusCode });
            console.error(`[uploadDocument] Ingest failed for ${file.originalname}:`, err.message);
        }
    }

    // If every file failed, say why. F23: a 422 (unreadable file) keeps its reason in the message.
    if (savedDocs.length === 0) {
        const allRejected = errors.every(e => e.status === 422);
        const reasons = errors.map(e => `${e.filename}: ${e.error}`);
        throw new ApiError(
            allRejected ? 422 : 500,
            allRejected ? reasons.join(" ") : "All file ingestions failed",
            reasons
        );
    }

    return res.status(201).json(
        new ApiResponse(
            201,
            { documents: savedDocs, errors },
            `${savedDocs.length} of ${req.files.length} document(s) uploaded successfully`
        )
    );
});

// 🔹 List
export const listDocuments = asyncHandler(async (req, res) => {
    const sessionId = req.params.id;

    // Ownership check — verify the session belongs to this user before listing its docs
    const session = await Session.findOne({ _id: sessionId, userId: req.user._id });
    if (!session) throw new ApiError(403, "Unauthorized session");

    const docs = await Document.find({ sessionId })
        .select("filename fileType fileSize status totalChunks pageCount error visionStats createdAt");

    return res.status(200).json(new ApiResponse(200, docs));
});

// 🔹 Delete
export const deleteDocument = asyncHandler(async (req, res) => {
    const doc = await Document.findById(req.params.id);

    if (!doc) throw new ApiError(404, "Document not found");

    // Ownership check — verify the document's session belongs to this user
    const session = await Session.findOne({ _id: doc.sessionId, userId: req.user._id });
    if (!session) throw new ApiError(403, "Unauthorized");

    await IngestJob.updateOne({ documentId: doc._id, status: { $in: ["pending", "processing"] } },
        { $set: { status: "cancelled", leaseUntil: null } });

    // Pending uploads have no vectors. Other states may have partial vectors.
    if (doc.status !== "uploading") {
        try {
            await axios.post(
                `${process.env.PYTHON_CLIENT_URL}/delete`,
                {
                    sessionId: doc.sessionId.toString(),
                    documentId: doc.vectorKey || doc._id.toString(),
                },
                {
                    headers: { "x-service-key": process.env.SERVICE_KEY },
                    timeout: 15000,
                }
            );
        } catch {
            throw new ApiError(502, "Could not remove document vectors; please retry");
        }
    }

    // Remove the original before its Mongo row. A failure leaves the row
    // available for retry. Older Cloudinary documents used the upload type.
    const originalId = doc.storageKey || doc.cloudinaryPublicId;
    if (originalId) {
        try {
            await objectStorage.deleteOriginal(
                originalId, doc.storageProvider || "cloudinary", doc.storageKey ? "private" : "upload",
            );
        } catch {
            throw new ApiError(502, "Could not remove the original file; please retry");
        }
    }
    await doc.deleteOne();
    if (doc.storageKey && doc.fileSize) {
        await Session.updateOne({ _id: doc.sessionId }, {
            $inc: { storageBytes: -doc.fileSize, storageFileCount: -1 },
        });
    }

    return res.status(200).json(new ApiResponse(200, {}, "Document deleted"));
});

// C24: resolve a citation only after checking document ownership; never expose storage keys.
export const openOriginal = asyncHandler(async (req, res) => {
    if (!/^[0-9a-f]{24}$/i.test(req.params.id)) throw new ApiError(400, "Invalid document ID");
    const page = req.query.page === undefined ? null : Number(req.query.page);
    if (page !== null && (!Number.isInteger(page) || page < 1 || page > 600)) {
        throw new ApiError(400, "Invalid page number");
    }
    const doc = await Document.findOne({ _id: req.params.id, userId: req.user._id, status: "ready" });
    if (!doc || !doc.storageKey) throw new ApiError(404, "Document not found");
    const signedUrl = await objectStorage.presignDownload(doc.storageKey, doc.storageProvider);
    const fragment = doc.fileType === "pdf" && page !== null ? `#page=${page}` : "";
    return res.redirect(302, `${signedUrl}${fragment}`);
});
