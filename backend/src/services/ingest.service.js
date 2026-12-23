import axios from "axios";
import { ApiError } from "../utils/ApiError.js";

export const ingestDocument = async ({ fileBuffer, downloadUrl, filename, mimetype, sessionId, documentId, owner, knownHashes, visionConsent }) => {
    try {
        const fileData = downloadUrl
            ? { downloadUrl }
            : { file_b64: fileBuffer.toString("base64") }; // Legacy unit path only.

        const response = await axios.post(
            `${process.env.PYTHON_CLIENT_URL}/ingest`,
            {
                ...fileData,
                filename,
                mimetype,
                sessionId,
                documentId,
                owner,
                knownHashes,
                visionConsent: visionConsent === true,
            },
            {
                headers: {
                    "x-service-key": process.env.SERVICE_KEY,
                    "Content-Type": "application/json",
                },
                // Object storage downloads and embedding may take several minutes.
                timeout: 1_800_000, // 30 minutes for long OCR/vision documents; worker renews its lease.

                // Kept for the legacy in-memory test path; signed URL payloads are small.
                maxBodyLength: Infinity,
                maxContentLength: Infinity,
            }
        );

        if (!response.data?.success) {
            const detail = response.data?.detail || response.data?.message || "Python ingest returned success: false";
            throw new ApiError(500, `Ingest failed: ${detail}`);
        }

        return {
            chunks: response.data.chunks_stored,
            pageCount: response.data.page_count,
            contentHash: response.data.content_hash,
            visionStats: response.data.vision_stats,
            summary: response.data.summary,
        };

    } catch (error) {
        if (error instanceof ApiError) throw error;

        // F23: Python rejects an unreadable/empty file with 422 and a user-facing reason; keep it.
        const detail = error.response?.data?.detail;
        if (error.response?.status === 422 && typeof detail === "string") {
            throw new ApiError(422, detail);
        }
        if (error.response?.status === 413 && typeof detail === "string") {
            throw new ApiError(413, detail);
        }

        if (error.code === "ECONNABORTED") {
            throw new ApiError(504, `Ingest timed out for file: ${filename}`);
        }
        if (error.code === "ECONNREFUSED") {
            throw new ApiError(503, "Python client is not reachable");
        }

        throw new ApiError(500, `Ingest service error: ${error.message}`);
    }
};

