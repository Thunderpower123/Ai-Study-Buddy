import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import { Session } from "../models/session.models.js";
import { Document } from "../models/document.models.js";
import { IngestJob } from "../models/ingest-job.models.js";
import { Message } from "../models/message.models.js";
import axios from "axios";
import { objectStorage } from "../services/object-storage.service.js";

// 🔹 Create
export const createSession = asyncHandler(async (req, res) => {
    const session = await Session.create({
        userId: req.user._id,
        title: "New Session",
    });

    return res.status(201).json(new ApiResponse(201, session));
});

// 🔹 Get all
export const getAllSessions = asyncHandler(async (req, res) => {
    const sessions = await Session.find({ userId: req.user._id }).sort({ createdAt: -1 });
    return res.status(200).json(new ApiResponse(200, sessions));
});

// 🔹 Get one
export const getSessionById = asyncHandler(async (req, res) => {
    // Ownership check — users can only read their own sessions
    const session = await Session.findOne({ _id: req.params.id, userId: req.user._id });

    if (!session) throw new ApiError(404, "Session not found");

    return res.status(200).json(new ApiResponse(200, session));
});

// 🔹 Delete (CASCADE)
export const deleteSession = asyncHandler(async (req, res) => {
    const sessionId = req.params.id;

    // Ownership check — must verify before doing any destructive operations
    const session = await Session.findOne({ _id: sessionId, userId: req.user._id });
    if (!session) throw new ApiError(404, "Session not found");

    const documents = await Document.find({ sessionId }).select("_id storageKey storageProvider cloudinaryPublicId").lean();
    const documentIds = documents.map(document => document._id).filter(Boolean);
    if (documentIds.length) await IngestJob.updateMany({
        documentId: { $in: documentIds }, status: { $in: ["pending", "processing"] },
    }, { $set: { status: "cancelled", leaseUntil: null } });

    // Step 1: Delete Pinecone namespace FIRST.
    // F9: if this fails we ABORT with 502 and touch nothing in MongoDB, so the user can simply
    // retry. (The Python route returns a real error status, so axios throws here. A namespace
    // that never existed counts as already deleted on the Python side, so empty sessions work.)
    // Steps 2-3 are three separate non-transactional calls, with the Session row last: if one
    // fails the session still exists, and a retry is safe because step 1 is idempotent.
    // Full retryable "deleting" state arrives with the job system (C3).
    try {
        await axios.post(
            `${process.env.PYTHON_CLIENT_URL}/delete-namespace`,
            { sessionId },
            {
                headers: { "x-service-key": process.env.SERVICE_KEY },
                timeout: 15000, // 15s — don't hang forever if Python client is down
            }
        );
    } catch (err) {
        console.error(`[deleteSession] Pinecone namespace delete failed for ${sessionId}:`, err.message);
        throw new ApiError(502, "Could not remove this session's study data. Nothing was deleted; please try again.");
    }

    // C2: remove each original only after ownership and vector cleanup. A
    // storage failure keeps the Mongo rows so deletion can be retried.
    try {
        for (const document of documents) {
            const originalId = document.storageKey || document.cloudinaryPublicId;
            if (originalId) await objectStorage.deleteOriginal(
                originalId, document.storageProvider || "cloudinary",
                document.storageKey ? "private" : "upload",
            );
        }
    } catch {
        throw new ApiError(502, "Could not remove original files; please retry");
    }

    // Step 2: Cascade delete MongoDB records
    await Document.deleteMany({ sessionId });
    await Message.deleteMany({ sessionId });
    await Session.findByIdAndDelete(sessionId);

    return res.status(200).json(new ApiResponse(200, {}, "Session deleted"));
});
