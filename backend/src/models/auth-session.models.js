import mongoose from "mongoose";

// F6: one row per signed-in device. Only hashes of refresh tokens are stored.
const authSessionSchema = new mongoose.Schema({
    userId: { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true, index: true },
    refreshHash: { type: String, required: true },
    previousHash: { type: String },
    rotatedAt: { type: Date },
    expiresAt: { type: Date, required: true },
    revokedAt: { type: Date, default: null },
    userAgent: { type: String },
}, { timestamps: true });

// MongoDB removes a row once its refresh token has expired
authSessionSchema.index({ expiresAt: 1 }, { expireAfterSeconds: 0 });

export const AuthSession = mongoose.model("AuthSession", authSessionSchema);
