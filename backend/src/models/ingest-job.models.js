import mongoose from "mongoose";

const ingestJobSchema = new mongoose.Schema({
  documentId:{ 
    type: mongoose.Schema.Types.ObjectId, 
    ref: "Document", 
    required: true, 
    unique: true 
  },

  status:{ 
    type: String, 
      enum: ["pending", "processing", "done", "failed", "cancelled"], 
      default: "pending", 
      index: true 
    },

  attempts: 
  { type: Number, 
    default: 0 
  },

  leaseUntil: 
  { type: Date, 
    default: null 
  },

  error: { type: String },
}, { timestamps: true });

ingestJobSchema.index({ status: 1, leaseUntil: 1, createdAt: 1 });
export const IngestJob = mongoose.model("IngestJob", ingestJobSchema);
