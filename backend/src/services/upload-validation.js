import { ApiError } from "../utils/ApiError.js";

export const MAX_FILE_BYTES = 150 * 1024 * 1024;
export const MAX_FILES = 25;
export const MAX_SESSION_STORAGE_BYTES = 1024 * 1024 * 1024;

const TYPES = {
    "application/pdf": { extension: ".pdf", fileType: "pdf" },
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": { extension: ".pptx", fileType: "pptx" },
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": { extension: ".docx", fileType: "docx" },
    "text/plain": { extension: ".txt", fileType: "text" },
    "text/markdown": { extension: ".md", fileType: "text" },
    "image/png": { extension: ".png", fileType: "image" },
    "image/jpeg": { extension: ".jpg", fileType: "image" },
};

// C2 signed uploads can check this manifest before issuing a URL. The Python
// service still has to check bytes after the browser uploads to object storage.
export function validateUploadIntent(file) {
    const type = TYPES[file?.mimetype];
    if (!type) throw new ApiError(422, "Unsupported file type");
    if (!file.originalname?.toLowerCase().endsWith(type.extension)) {
        throw new ApiError(422, "File extension does not match its type");
    }
    if (!Number.isSafeInteger(file.size) || file.size <= 0) {
        throw new ApiError(422, "File is empty or unreadable");
    }
    if (file.size > MAX_FILE_BYTES) {
        throw new ApiError(413, "File exceeds the 150 MB limit");
    }
    return type;
}

// Browser MIME and filename are both client-controlled. Check the bytes before
// creating a Document or sending anything to the Python extractor.
export function validateUploadBytes(file) {
    const type = validateUploadIntent(file);
    if (!Buffer.isBuffer(file.buffer) || file.buffer.length === 0) {
        throw new ApiError(422, "File is empty or unreadable");
    }
    if (file.buffer.length > MAX_FILE_BYTES) {
        throw new ApiError(413, "File exceeds the 150 MB limit");
    }
    if (file.mimetype === "application/pdf") {
        if (file.buffer.subarray(0, 5).toString("ascii") !== "%PDF-") {
            throw new ApiError(422, "PDF signature does not match file type");
        }
    } else if (type.fileType === "docx" || type.fileType === "pptx") {
        const signature = file.buffer.subarray(0, 4).toString("hex");
        if (!["504b0304", "504b0506", "504b0708"].includes(signature)) {
            throw new ApiError(422, "Office file signature does not match file type");
        }
    } else if (type.fileType === "image") {
        const png = file.buffer.subarray(0, 8).toString("hex") === "89504e470d0a1a0a";
        const jpeg = file.buffer.subarray(0, 3).toString("hex") === "ffd8ff";
        if ((file.mimetype === "image/png" && !png) || (file.mimetype === "image/jpeg" && !jpeg)) {
            throw new ApiError(422, "Image signature does not match file type");
        }
    } else {
        try {
            new TextDecoder("utf-8", { fatal: true }).decode(file.buffer);
        } catch {
            throw new ApiError(422, "Text file is not valid UTF-8");
        }
        if (file.buffer.includes(0)) {
            throw new ApiError(422, "Text file contains binary data");
        }
    }
    return type;
}
