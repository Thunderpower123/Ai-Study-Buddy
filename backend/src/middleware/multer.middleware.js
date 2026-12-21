import multer from "multer";
import { ApiError } from "../utils/ApiError.js";
import { MAX_FILE_BYTES } from "../services/upload-validation.js";

const storage = multer.memoryStorage();

const fileFilter = (req, file, cb) => {
    const allowed = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
        "text/markdown",
    ];

    if (allowed.includes(file.mimetype)) {
        cb(null, true);
    } else {
        cb(new ApiError(400, "Unsupported file type"), false);
    }
};

export const upload = multer({
    storage,
    limits: { fileSize: MAX_FILE_BYTES }, // C4: 150 MiB per file
    fileFilter,
});
