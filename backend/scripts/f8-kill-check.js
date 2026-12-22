// F8: kill a real worker mid-ingest and check that a second worker finishes the job.
// Usage (from backend/, Python service running, NO other worker running):
//   node --env-file=.env scripts/f8-kill-check.js                 list ready documents
//   node --env-file=.env scripts/f8-kill-check.js <documentId>    run the test
//   add --full-lease to wait out the real 12-minute lease instead of expiring it
import { spawn, spawnSync } from "node:child_process";
import path from "node:path";
import mongoose from "mongoose";
import connectDB from "../src/db/index.js";
import { Document } from "../src/models/document.models.js";
import { IngestJob } from "../src/models/ingest-job.models.js";

const [documentId] = process.argv.slice(2).filter(a => !a.startsWith("--"));
const fullLease = process.argv.includes("--full-lease");
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const workers = [];
const startWorker = () => {
  const child = spawn(process.execPath, ["--env-file=.env", "src/worker.js"], { stdio: "inherit" });
  workers.push(child);
  return child;
};

async function waitFor(check, timeoutMs, label) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end) {
    const job = await IngestJob.findOne({ documentId }).lean();
    if (check(job)) return job;
    await sleep(500);
  }
  throw new Error(`Timed out waiting for ${label}`);
}

function vectorCount(sessionId, vectorKey) {
  const cwd = path.resolve("../client");
  const python = path.join(cwd, process.platform === "win32" ? "venv/Scripts/python.exe" : "venv/bin/python");
  const run = spawnSync(python, ["-m", "eval.count_vectors", sessionId, vectorKey], { cwd, encoding: "utf8" });
  const match = run.stdout?.match(/VECTORS=(\d+)/);
  return match ? Number(match[1]) : null;
}

await connectDB();
try {
  if (!documentId) {
    const ready = await Document.find({ status: "ready", storageKey: { $ne: null } })
      .select("filename totalChunks fileSize").sort({ fileSize: -1 }).limit(20).lean();
    for (const d of ready) console.log(String(d._id), d.totalChunks, "chunks", d.filename);
  } else {
    const before = await Document.findById(documentId).lean();
    if (before?.status !== "ready" || !before.storageKey) throw new Error("Pick a ready uploaded document");
    await IngestJob.updateOne({ documentId }, { $set: { status: "pending", attempts: 0, leaseUntil: null } },
      { upsert: true });
    await Document.updateOne({ _id: documentId }, { $set: { status: "pending" } });
    await sleep(5000);
    if ((await IngestJob.findOne({ documentId }).lean()).status !== "pending") {
      throw new Error("Another worker claimed the job. Stop it and rerun.");
    }

    const first = startWorker();
    await waitFor(job => job.status === "processing", 60_000, "first claim");
    await sleep(3000);
    first.kill("SIGKILL");
    const killed = await IngestJob.findOne({ documentId }).lean();
    if (killed.status !== "processing") throw new Error("Job finished before the kill; use a larger document");
    console.log("Worker killed while job was processing");
    if (!fullLease) await IngestJob.updateOne({ documentId }, { $set: { leaseUntil: new Date(0) } });

    startWorker();
    const job = await waitFor(j => ["done", "failed"].includes(j.status), 30 * 60_000, "recovery");
    const after = await Document.findById(documentId).lean();
    const vectors = vectorCount(String(after.sessionId), after.vectorKey);
    const passed = job.status === "done" && after.status === "ready" && job.attempts === 2
      && vectors === after.totalChunks;
    console.log({ passed, job: job.status, attempts: job.attempts, document: after.status,
      chunksBefore: before.totalChunks, chunksAfter: after.totalChunks, vectors,
      lease: fullLease ? "real 12 minutes" : "expired by the script", error: after.error });
    process.exitCode = passed ? 0 : 1;
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  workers.forEach(child => child.kill("SIGKILL"));
  await mongoose.disconnect();
}
