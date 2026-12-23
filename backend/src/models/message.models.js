import mongoose from "mongoose";

const messageSchema = new mongoose.Schema({
    sessionId: {
        type: mongoose.Schema.Types.ObjectId,
        ref: "Session",
        required: true,
    },
    role: {
        type: String,
        enum: ["user", "assistant"],
    },
    content: {
        type: String,
        required: true,
    },
    sources: [
        {
            filename: String,
            section: String,
            documentId: String,
            pageStart: Number,
            citation: Number,
        },
    ],
    confidence: {
        // Python client returns a string label: "high" | "medium" | "low"
        // (see rag/retrieve.py — confidence is derived from avg Pinecone score)
        // Do NOT use Number here — Mongoose will reject the string and every
        // assistant message save will silently fail.
        type: String,
        enum: ["high", "medium", "low"],
    },
    mode: {
        type: String,
        enum: ["grounded", "extended"],
    },
}, { timestamps: true });

// F16: history reads and cascade deletes filter by sessionId; _id is time-ordered, so it doubles as the cursor
messageSchema.index({ sessionId: 1, _id: 1 });

export const Message = mongoose.model("Message", messageSchema);


