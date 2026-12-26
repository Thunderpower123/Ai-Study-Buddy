import express from 'express';
import { validateApiRequest } from './middleware/validate.js';
import cors from 'cors';
import cookieParser from 'cookie-parser';
import multer from 'multer';
import { securityHeaders } from './middleware/security.js';

import authRouter    from "./routes/auth.route.js";
import studentRoutes from "./routes/student.route.js";
import profileRoutes from "./routes/profile.route.js";
import chatRoutes    from "./routes/chat.route.js";
import sessionRoutes from "./routes/session.route.js";
import documentRoutes from "./routes/document.route.js";
import { requestId, errorHandler } from "./middleware/errorHandler.js";



const app = express();
app.disable("x-powered-by");
app.use(securityHeaders);

// F17: request id on every request (returned in X-Request-Id and in error bodies)
app.use(requestId);

// --------------------
// Middleware
// --------------------
app.use(cors({
    origin: process.env.CORS_ORIGIN || "http://localhost:5173",
    credentials: true,
    methods: ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allowedHeaders: ["Content-Type", "Authorization"],
    exposedHeaders: ["X-Request-Id"],
}));

// JSON limit: chat messages and profile data are small.
// Files come through multer (memoryStorage) which bypasses this middleware,
// so this limit does NOT affect file uploads — multer handles those separately.
// 1mb is plenty for any JSON payload this app will ever send.
app.use(express.json({ limit: "1mb" }));
app.use(express.urlencoded({ extended: true, limit: "1mb" }));
app.use(cookieParser());
app.use("/api", validateApiRequest);

// --------------------
// Routes
// --------------------
// Auth: /api/users/register  /api/users/login  /api/users/google  etc.
app.use("/api/users", authRouter);

// Student details: /api/student-details
app.use("/api", studentRoutes);

// Profile: /api/profile
app.use("/api", profileRoutes);

// Chat: /api/chat/:sessionId
app.use("/api", chatRoutes);

app.use("/api", sessionRoutes);
app.use("/api", documentRoutes);

// --------------------
// Health check
// --------------------
app.get("/health", (req, res) => {
    res.status(200).json({ status: "ok", service: "backend", port: process.env.PORT || 8000 });
});

// --------------------
// 404 handler
// --------------------
app.use((req, res) => {
    res.status(404).json({
        success: false,
        message: `Route ${req.originalUrl} not found`,
    });
});

// --------------------
// Multer error handler
// --------------------
app.use((err, req, res, next) => {
    if (err instanceof multer.MulterError) {
        const messages = {
            LIMIT_FILE_SIZE:       "File too large. Maximum size per file is 150 MB.",
            LIMIT_FILE_COUNT:      "Too many files. Maximum is 25 files per upload.",
            LIMIT_UNEXPECTED_FILE: `Unexpected field name '${err.field}'. Use 'files' as the field name.`,
        };
        return res.status(400).json({
            success: false,
            message: messages[err.code] || `Upload error: ${err.message}`,
        });
    }
    next(err);
});

// --------------------
// Global error handler
// --------------------
// F17 + F27: generic 500s with a request id, 400 for malformed ids/JSON (see middleware/errorHandler.js)
app.use(errorHandler);

export { app };
