import mongoose from "mongoose";

const documentSchema = new mongoose.Schema({
    sessionId: {
        type: mongoose.Schema.Types.ObjectId,
        ref: "Session",
        required: true,
    },
    filename: {
        type: String,
        required: true,
    },
    fileType: {
        type: String,
        enum: ["pdf", "pptx", "docx", "text", "image"],
    },
    totalChunks: {
        type: Number,
    },
    fileSize: {
        type: Number, // Original bytes; counted toward the C4 per-session storage quota.
        min: 0,
        default: 0,
    },
    userId: {
        type: mongoose.Schema.Types.ObjectId,
        ref: "User",
        index: true,
    },
    status: {
        type: String,
        enum: ["uploading", "pending", "processing", "ready", "failed"],
        default: "processing",
    },
    contentHash: { type: String }, // SHA-256 of the original bytes.
    visionConsent: { type: Boolean, default: false }, // Explicit per-upload cloud vision choice.
    visionStats: { type: mongoose.Schema.Types.Mixed }, // Page counts, token usage, estimated cost.
    storageKey: { type: String }, // Random provider key for the stored original (C2).
    storageProvider: { type: String, enum: ["cloudinary", "r2"] },
    vectorKey: { type: String }, // Random key used in vector IDs, unrelated to Mongo IDs.
    pageCount: { type: Number, min: 0 },
    schemaVersion: { type: Number, default: 2 },
    error: { type: String },
    summary: {
        type: String,
    },
    cloudinaryUrl: {
        type: String, // Cloudinary secure_url returned after upload
    },
    cloudinaryPublicId: {
        type: String, // needed to delete the file from Cloudinary later
    },
}, { timestamps: true });

// F16: document list and cascade deletes filter by sessionId
documentSchema.index({ sessionId: 1 });

export const Document = mongoose.model("Document", documentSchema);
