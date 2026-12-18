import { randomUUID } from "node:crypto";
import { ApiError } from "../utils/ApiError.js";

// F17: every request gets an id that is returned to the client and logged,
// so a user-reported failure can be traced without exposing internals.
export const requestId = (req, res, next) => {
    req.id = randomUUID();
    res.set("X-Request-Id", req.id);
    next();
};

const GENERIC = "Something went wrong. Please try again.";

// F17 + F27: authored ApiError messages pass through; known client errors map to 4xx;
// anything else is logged in full and answered with a generic message plus the request id.
export const errorHandler = (err, req, res, next) => {
    if (res.headersSent) return next(err);

    let status = 500;
    let message = GENERIC;

    if (err instanceof ApiError) {
        status = err.statusCode;
        message = err.message;
    } else if (err?.name === "CastError") {
        status = 400; // F27: malformed ObjectId or value in a URL or body
        message = "Invalid identifier in request";
    } else if (err?.type === "entity.parse.failed") {
        status = 400;
        message = "Invalid JSON in request body";
    } else if (err?.type === "entity.too.large") {
        status = 413;
        message = "Request body too large";
    }

    console.error(`[${req.id}] ${req.method} ${req.originalUrl} -> ${status}`, status >= 500 ? err : err?.message);

    res.status(status).json({
        success: false,
        message,
        requestId: req.id,
        ...(process.env.NODE_ENV === "development" && { stack: err?.stack }),
    });
};
