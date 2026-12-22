// Live Day 9 check on a disposable session and uploaded original.
// From backend/: node --env-file=.env scripts/day9-live-optin-check.js <pdf-or-png-path>
import { readFile } from "node:fs/promises";
import path from "node:path";
import { randomUUID } from "node:crypto";
import axios from "axios";
import mongoose from "mongoose";
import connectDB from "../src/db/index.js";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { IngestJob } from "../src/models/ingest-job.models.js";
import { requestUploadUrl, completeUpload } from "../src/controllers/direct-upload.controller.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import { processNextIngestJob } from "../src/services/ingest-worker.js";

const sourcePath = process.argv[2];
const extension = path.extname(sourcePath || "").toLowerCase();
const mimetype = { ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg" }[extension];
if (!mimetype) throw new Error("Give a PDF, PNG, or JPEG path");

function call(handler, req) {
  return new Promise((resolve, reject) => {
    const res = { status(code) { this.code = code; return this; }, json(body) {
      resolve({ code: this.code, body }); return this;
    } };
    handler(req, res, reject);
  });
}

const payload = await readFile(sourcePath);
await connectDB();
let session, docId, storageKey;
try {
  const active = await IngestJob.countDocuments({ status: { $in: ["pending", "processing"] } });
  if (active) throw new Error("Other ingest jobs are active; run this check in isolation");
  const ownerDoc = await Document.findOne({ userId: { $ne: null }, status: "ready" }).lean();
  if (!ownerDoc) throw new Error("No existing owner for a disposable test session");
  session = await Session.create({ userId: ownerDoc.userId, title: `Day 9 opt-in check ${randomUUID()}` });
  const req = { params: { id: String(session._id) }, user: { _id: ownerDoc.userId },
    body: { filename: path.basename(sourcePath), mimetype, size: payload.length, visionConsent: true } };
  const signed = (await call(requestUploadUrl, req)).body.data;
  docId = signed.documentId;
  const doc = await Document.findById(docId);
  storageKey = doc.storageKey;
  if (!doc.visionConsent) throw new Error("Upload URL request did not save vision consent");
  if (signed.method !== "POST") throw new Error("This check expects configured Cloudinary storage");
  const form = new FormData();
  for (const [name, value] of Object.entries(signed.fields)) form.append(name, String(value));
  form.append("file", new Blob([payload], { type: mimetype }), path.basename(sourcePath));
  const uploaded = await fetch(signed.uploadUrl, { method: "POST", body: form });
  if (!uploaded.ok) throw new Error(`Object upload failed with ${uploaded.status}`);
  const uploadReceipt = await uploaded.json();
  console.log({ uploadResourceType: uploadReceipt.resource_type,
    uploadDeliveryType: uploadReceipt.type,
    publicIdMatchesKey: uploadReceipt.public_id === storageKey });
  let completed;
  for (let retry = 0; retry < 5; retry++) {
    try {
      completed = await call(completeUpload, { params: { id: String(docId) }, user: { _id: ownerDoc.userId } });
      break;
    } catch (error) {
      if (retry === 4) throw error;
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
  }
  if (completed.code !== 202) throw new Error("Upload did not queue ingestion");
  await processNextIngestJob();
  const [after, job] = await Promise.all([Document.findById(docId).lean(), IngestJob.findOne({ documentId: docId }).lean()]);
  const stats = after.visionStats;
  const passed = after.status === "ready" && job.status === "done" && after.totalChunks > 0
    && stats?.pages_vision === 1 && stats.pages_failed_vision === 0;
  console.log({ passed, document: after.status, job: job.status, chunks: after.totalChunks,
    pages: after.pageCount, visionStats: stats });
  if (!passed) process.exitCode = 1;
} catch (error) {
  console.error("Day 9 live check failed:", error.message);
  process.exitCode = 1;
} finally {
  if (session) {
    try {
      await axios.post(`${process.env.PYTHON_CLIENT_URL}/delete-namespace`,
        { sessionId: String(session._id) },
        { headers: { "x-service-key": process.env.SERVICE_KEY }, timeout: 30000 });
      if (storageKey) await objectStorage.deleteOriginal(storageKey, "cloudinary");
      if (docId) await IngestJob.deleteOne({ documentId: docId });
      if (docId) await Document.deleteOne({ _id: docId });
      await Session.deleteOne({ _id: session._id });
      console.log("Disposable vectors, original, document, job, and session removed");
    } catch (error) {
      console.error("Cleanup incomplete for disposable session", String(session._id), error.message);
      process.exitCode = 1;
    }
  }
  await mongoose.disconnect();
}
