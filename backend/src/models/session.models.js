import mongoose from "mongoose";

const sessionSchema = new mongoose.Schema({
    userId: {
        type: mongoose.Schema.Types.ObjectId,
        ref: "User",
        required: true,
    },
    title: {
        type: String,
        required: true,
    },
    lastMode: {
        type: String,
        enum: ["grounded", "extended"],
        default: "grounded",
    },
    storageBytes: {
        type: Number, // C2 reservation of originals in this session.
        min: 0,
        default: 0,
    },
    storageFileCount: {
        type: Number, // Counts pending and stored direct uploads toward the 25-file session limit.
        min: 0,
        default: 0,
    },
}, { timestamps: true });

// F16: the session list filters by userId and sorts newest first
sessionSchema.index({ userId: 1, createdAt: -1 });

export const Session = mongoose.model("Session", sessionSchema);
