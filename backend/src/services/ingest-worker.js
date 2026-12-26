import { IngestJob } from "../models/ingest-job.models.js";
import { Document } from "../models/document.models.js";
import { objectStorage } from "./object-storage.service.js";
import { ingestDocument } from "./ingest.service.js";
import { ownerTokenFor } from "../utils/vectorTokens.js";
import axios from "axios";

const LEASE_MS = 12 * 60 * 1000;
const MAX_ATTEMPTS = 3;
let active = false;

export async function processNextIngestJob({ jobId } = {}) {
  if (active) return false;
  active = true;
  let heartbeat;
  try {
    const now = new Date();
    const exhausted = await IngestJob.find({ ...(jobId ? { _id: jobId } : {}), status: "processing", leaseUntil: { $lt: now },
      attempts: { $gte: MAX_ATTEMPTS } }).select("_id documentId").lean();
    for (const stale of exhausted) {
      await IngestJob.updateOne({ _id: stale._id, status: "processing" },
        { $set: { status: "failed", error: "Worker stopped before ingestion completed", leaseUntil: null } });
      await Document.updateOne({ _id: stale.documentId, status: "processing" },
        { $set: { status: "failed", error: "Ingestion stopped; please upload again" } });
    }
    const job = await IngestJob.findOneAndUpdate({
      ...(jobId ? { _id: jobId } : {}),
      attempts: { $lt: MAX_ATTEMPTS },
      $or: [{ status: "pending" }, { status: "processing", leaseUntil: { $lt: now } }],
    }, { $set: { status: "processing", leaseUntil: new Date(Date.now() + LEASE_MS) },
      $inc: { attempts: 1 } }, { sort: { createdAt: 1 }, new: true });
    if (!job) return false;
    // A long OCR or vision job may run longer than one lease. Renew only the
    // attempt we claimed; a killed worker stops renewing and can be reclaimed.
    heartbeat = setInterval(async () => {
      try {
        await IngestJob.updateOne({ _id: job._id, status: "processing", attempts: job.attempts },
          { $set: { leaseUntil: new Date(Date.now() + LEASE_MS) } });
      } catch (error) {
        console.error("Could not renew ingest lease:", error.message);
      }
    }, 60_000);
    heartbeat.unref?.();
    const doc = await Document.findById(job.documentId);
    if (!doc) {
      await IngestJob.deleteOne({ _id: job._id });
      return true;
    }
    try {
      doc.status = "processing";
      await doc.save();
      const mime = { pdf: "application/pdf", pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        text: doc.filename.toLowerCase().endsWith(".md") ? "text/markdown" : "text/plain",
        image: doc.filename.toLowerCase().endsWith(".png") ? "image/png" : "image/jpeg" }[doc.fileType];
      const downloadUrl = await objectStorage.presignDownload(doc.storageKey, doc.storageProvider);
      const knownHashes = (await Document.distinct("contentHash", {
        sessionId: doc.sessionId, userId: doc.userId, status: "ready", _id: { $ne: doc._id },
      })).filter(Boolean);
      const result = await ingestDocument({ knownHashes, downloadUrl, filename: doc.filename, mimetype: mime,
        visionConsent: doc.visionConsent === true,
        sessionId: String(doc.sessionId), documentId: doc.vectorKey, owner: ownerTokenFor(doc.userId) });
      const latestJob = await IngestJob.findById(job._id);
      if (latestJob?.status === "cancelled" || !await Document.exists({ _id: doc._id })) {
        await axios.post(`${process.env.PYTHON_CLIENT_URL}/delete`, {
          sessionId: String(doc.sessionId), documentId: doc.vectorKey,
        }, { headers: { "x-service-key": process.env.SERVICE_KEY }, timeout: 15000 });
        return true;
      }
      await Document.updateOne({ _id: doc._id, status: "processing" }, { $set: {
        status: "ready", totalChunks: result.chunks, pageCount: result.pageCount,
        contentHash: result.contentHash, error: null,
        visionStats: result.visionStats || null,
        summary: result.summary || null,
      } });
      await IngestJob.updateOne({ _id: job._id, status: "processing" }, { $set: { status: "done", leaseUntil: null } });
    } catch (error) {
      const retry = job.attempts < MAX_ATTEMPTS && ![413, 422].includes(error.statusCode);
      const reason = [413, 422].includes(error.statusCode) ? error.message : "Ingestion failed";
      await Document.updateOne({ _id: doc._id }, { $set: { status: retry ? "pending" : "failed", error: reason } });
      await IngestJob.updateOne({ _id: job._id, status: "processing" }, { $set: {
        status: retry ? "pending" : "failed", error: reason, leaseUntil: null,
      } });
    }
    return true;
  } finally {
    if (heartbeat) clearInterval(heartbeat);
    active = false;
  }
}

export function startIngestWorker({ processJob = processNextIngestJob, intervalMs = 2000 } = {}) {
  let stopped = false;
  let pending = null;
  const tick = () => {
    if (stopped || pending) return;
    pending = Promise.resolve().then(processJob).catch(error =>
      console.error("Ingest worker failed:", error.message)).finally(() => { pending = null; });
  };
  const timer = setInterval(tick, intervalMs);
  timer.unref();
  return async () => {
    stopped = true;
    clearInterval(timer);
    if (pending) await pending;
  };
}

