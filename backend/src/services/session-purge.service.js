import axios from "axios";
import { Session } from "../models/session.models.js";
import { Document } from "../models/document.models.js";
import { IngestJob } from "../models/ingest-job.models.js";
import { Message } from "../models/message.models.js";
import { objectStorage } from "./object-storage.service.js";
import { ApiError } from "../utils/ApiError.js";

// Removes one session's data. The caller checks ownership first.
// Order: jobs, vectors (and chat cache), originals, Mongo rows, session row last.
// Any failure keeps the session row, so calling this again is safe.
export async function purgeSession(sessionId) {
    const documents = await Document.find({ sessionId }).select("_id storageKey storageProvider cloudinaryPublicId").lean();
    const documentIds = documents.map(document => document._id).filter(Boolean);
    if (documentIds.length) await IngestJob.updateMany({
        documentId: { $in: documentIds }, status: { $in: ["pending", "processing"] },
    }, { $set: { status: "cancelled", leaseUntil: null } });

    try {
        await axios.post(
            `${process.env.PYTHON_CLIENT_URL}/delete-namespace`,
            { sessionId: String(sessionId) },
            { headers: { "x-service-key": process.env.SERVICE_KEY }, timeout: 15000 },
        );
    } catch (err) {
        console.error(`[purgeSession] namespace delete failed for ${sessionId}:`, err.message);
        throw new ApiError(502, "Could not remove this session's study data. Nothing was deleted; please try again.");
    }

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

    await Document.deleteMany({ sessionId });
    await Message.deleteMany({ sessionId });
    await Session.findByIdAndDelete(sessionId);
}
