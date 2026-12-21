import { randomUUID } from "node:crypto";
import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import { Session } from "../models/session.models.js";
import { Document } from "../models/document.models.js";
import { ownerTokenFor } from "../utils/vectorTokens.js";
import {
    MAX_FILES, MAX_SESSION_STORAGE_BYTES, validateUploadIntent,
} from "../services/upload-validation.js";
import { objectStorage } from "../services/object-storage.service.js";
import { ingestDocument } from "../services/ingest.service.js";

export const uploadLimits = asyncHandler(async (_req, res) => {
    const provider = objectStorage.currentProvider();
    return res.status(200).json(new ApiResponse(200, {
        provider, maxFileBytes: objectStorage.maxUploadBytes(provider),
        maxFiles: MAX_FILES, maxSessionBytes: MAX_SESSION_STORAGE_BYTES,
    }));
});

// The browser sends metadata here, then uploads directly to the selected provider. Node never
// receives the file body. The reservation is atomic across concurrent requests.
export const requestUploadUrl = asyncHandler(async (req, res) => {
    const session = await Session.findOne({ _id: req.params.id, userId: req.user._id });
    if (!session) throw new ApiError(403, "Unauthorized session");

    const provider = objectStorage.assertUploadsEnabled();
    const { filename, mimetype, size } = req.body || {};
    const type = validateUploadIntent({ originalname: filename, mimetype, size });
    const providerLimit = objectStorage.maxUploadBytes(provider);
    if (size > providerLimit) {
        throw new ApiError(413, `Cloudinary raw file limit is ${providerLimit / 1000000} MB for this account`);
    }
    // Older documents predate the reservation counter. No legacy upload route
    // remains, so this count is stable while the atomic counter handles new ones.
    const [legacy] = await Document.aggregate([
        { $match: { sessionId: session._id, storageKey: null } },
        { $group: { _id: null, count: { $sum: 1 }, bytes: { $sum: "$fileSize" } } },
    ]);
    const legacyFileCount = legacy?.count || 0;
    const legacyBytes = legacy?.bytes || 0;
    const reserved = await Session.findOneAndUpdate({
        _id: session._id,
        userId: req.user._id,
        $expr: { $and: [
            { $lte: [
                { $add: [{ $ifNull: ["$storageBytes", 0] }, legacyBytes, size] },
                MAX_SESSION_STORAGE_BYTES,
            ] },
            { $lt: [
                { $add: [{ $ifNull: ["$storageFileCount", 0] }, legacyFileCount] }, MAX_FILES,
            ] },
        ] },
    }, { $inc: { storageBytes: size, storageFileCount: 1 } }, { new: true });
    if (!reserved) throw new ApiError(413, "1 GB or 25-file session limit exceeded");

    let doc;
    try {
        doc = await Document.create({
            sessionId: session._id,
            userId: req.user._id,
            filename,
            fileType: type.fileType,
            fileSize: size,
            status: "uploading",
            storageProvider: provider,
            storageKey: objectStorage.newStorageKey(type.fileType),
            vectorKey: randomUUID(),
            schemaVersion: 2,
        });
        const upload = await objectStorage.presignUpload(doc.storageKey, mimetype, provider);
        return res.status(201).json(new ApiResponse(201, {
            documentId: doc._id,
            ...upload,
        }));
    } catch (error) {
        if (doc) await doc.deleteOne();
        await Session.updateOne({ _id: session._id }, { $inc: { storageBytes: -size, storageFileCount: -1 } });
        throw error;
    }
});

export const completeUpload = asyncHandler(async (req, res) => {
    const doc = await Document.findOne({ _id: req.params.id, userId: req.user._id });
    if (!doc) throw new ApiError(404, "Document not found");
    if (doc.status !== "uploading") throw new ApiError(409, "Upload is not pending");
    const provider = doc.storageProvider || "cloudinary";

    let object;
    try {
        object = await objectStorage.inspectOriginal(doc.storageKey, provider);
    } catch (error) {
        if (error?.http_code === 404 || error?.name === "NotFound" || error?.$metadata?.httpStatusCode === 404) {
            throw new ApiError(409, "File has not reached object storage");
        }
        throw new ApiError(502, "Could not verify uploaded file");
    }
    if (object.size !== doc.fileSize) {
        throw new ApiError(422, "Uploaded size does not match the selected file");
    }
    if (object.key !== doc.storageKey || (provider === "cloudinary" &&
        (object.resourceType !== "raw" || object.deliveryType !== "private"))) {
        throw new ApiError(422, "Uploaded asset does not match the upload request");
    }
    const mimetype = {
        pdf: "application/pdf",
        pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        text: doc.filename.toLowerCase().endsWith(".md") ? "text/markdown" : "text/plain",
    }[doc.fileType];
    if (provider === "r2" && object.contentType !== mimetype) {
        throw new ApiError(422, "Uploaded content type does not match the selected file");
    }
    doc.status = "processing";
    await doc.save();
    try {
        const downloadUrl = await objectStorage.presignDownload(doc.storageKey, provider);
        const ingestion = await ingestDocument({
            downloadUrl,
            filename: doc.filename,
            mimetype,
            sessionId: doc.sessionId.toString(),
            documentId: doc.vectorKey,
            owner: ownerTokenFor(req.user._id),
        });
        doc.totalChunks = ingestion.chunks;
        doc.pageCount = ingestion.pageCount;
        doc.contentHash = ingestion.contentHash;
        doc.status = "ready";
        doc.error = undefined;
        await doc.save();
        return res.status(200).json(new ApiResponse(200, {
            _id: doc._id, filename: doc.filename, fileType: doc.fileType,
            fileSize: doc.fileSize, status: doc.status,
            totalChunks: doc.totalChunks, pageCount: doc.pageCount,
        }));
    } catch (error) {
        doc.status = "failed";
        doc.error = [413, 422].includes(error.statusCode) ? error.message : "Ingestion failed";
        await doc.save();
        throw error;
    }
});
