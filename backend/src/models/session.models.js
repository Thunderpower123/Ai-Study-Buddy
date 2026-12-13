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
}, { timestamps: true });

export const Session = mongoose.model("Session", sessionSchema);
