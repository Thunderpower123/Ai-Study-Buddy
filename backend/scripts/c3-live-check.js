// One-off integration check: duplicate bytes must fail before extraction.
import crypto from "node:crypto";
import mongoose from "mongoose";
import connectDB from "../src/db/index.js";
import { Document } from "../src/models/document.models.js";
import { IngestJob } from "../src/models/ingest-job.models.js";
import { processNextIngestJob } from "../src/services/ingest-worker.js";

await connectDB();
let duplicate;
try {
  const otherJobs = await IngestJob.countDocuments({ status: { $in: ["pending", "processing"] } });
  if (otherJobs) throw new Error("Other jobs are active; rerun in isolation");
  const source = await Document.findOne({ status: "ready", contentHash: { $exists: true, $ne: null }, storageKey: { $exists: true, $ne: null } }).lean();
  if (!source) throw new Error("No ready document with a content hash and stored original");
  duplicate = await Document.create({ sessionId: source.sessionId, userId: source.userId,
    filename: source.filename, fileType: source.fileType, fileSize: source.fileSize,
    status: "pending", storageKey: source.storageKey, storageProvider: source.storageProvider,
    vectorKey: crypto.randomUUID() });
  await IngestJob.create({ documentId: duplicate._id, status: "pending" });
  await processNextIngestJob();
  const [doc, job] = await Promise.all([Document.findById(duplicate._id).lean(), IngestJob.findOne({ documentId: duplicate._id }).lean()]);
  const passed = doc.status === "failed" && job.status === "failed" && doc.totalChunks == null
    && /already uploaded/i.test(doc.error || "");
  console.log({ passed, document: doc.status, job: job.status, attempts: job.attempts,
    chunks: doc.totalChunks ?? 0, reason: doc.error });
  if (!passed) process.exitCode = 1;
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  if (duplicate) {
    await IngestJob.deleteOne({ documentId: duplicate._id });
    await Document.deleteOne({ _id: duplicate._id });
  }
  await mongoose.disconnect();
}
