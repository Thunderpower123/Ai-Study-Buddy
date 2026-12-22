import { test, mock } from "node:test";
import assert from "node:assert/strict";
import axios from "axios";
import { IngestJob } from "../src/models/ingest-job.models.js";
import { Document } from "../src/models/document.models.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import { processNextIngestJob } from "../src/services/ingest-worker.js";

test("worker sends hashes of ready files in the session so duplicates are rejected early", async () => {
  let body, filter;
  process.env.OWNER_TOKEN_SECRET ||= "test-secret";
  const doc = { _id: "d2", sessionId: "s1", userId: "u1", filename: "a.pdf", fileType: "pdf",
    vectorKey: "v2", storageKey: "k", save: async () => {} };
  mock.method(objectStorage, "presignDownload", async () => "http://signed");
  mock.method(IngestJob, "find", () => ({ select: () => ({ lean: async () => [] }) }));
  mock.method(IngestJob, "findOneAndUpdate", async () => ({ _id: "j", documentId: "d2", attempts: 1 }));
  mock.method(IngestJob, "findById", async () => ({ status: "processing" }));
  mock.method(IngestJob, "updateOne", async () => ({}));
  mock.method(Document, "findById", async () => doc);
  mock.method(Document, "exists", async () => true);
  mock.method(Document, "updateOne", async () => ({}));
  mock.method(Document, "distinct", async (_field, f) => { filter = f; return ["abc"]; });
  mock.method(axios, "post", async (_url, payload) => {
    body = payload;
    return { data: { success: true, chunks_stored: 1 } };
  });
  try {
    await processNextIngestJob();
    assert.deepEqual(body.knownHashes, ["abc"]);
    assert.deepEqual(filter, { sessionId: "s1", userId: "u1", status: "ready", _id: { $ne: "d2" } });
  } finally { mock.restoreAll(); }
});

test("worker forwards a document's explicit vision consent", async () => {
  let body;
  process.env.OWNER_TOKEN_SECRET ||= "test-secret";
  const doc = { _id: "d3", sessionId: "s1", userId: "u1", filename: "scan.pdf", fileType: "pdf",
    vectorKey: "v3", storageKey: "k", visionConsent: true, save: async () => {} };
  mock.method(objectStorage, "presignDownload", async () => "http://signed");
  mock.method(IngestJob, "find", () => ({ select: () => ({ lean: async () => [] }) }));
  mock.method(IngestJob, "findOneAndUpdate", async () => ({ _id: "j", documentId: "d3", attempts: 1 }));
  mock.method(IngestJob, "findById", async () => ({ status: "processing" }));
  mock.method(IngestJob, "updateOne", async () => ({}));
  mock.method(Document, "findById", async () => doc);
  mock.method(Document, "exists", async () => true);
  mock.method(Document, "updateOne", async () => ({}));
  mock.method(Document, "distinct", async () => []);
  mock.method(axios, "post", async (_url, payload) => {
    body = payload;
    return { data: { success: true, chunks_stored: 1 } };
  });
  try {
    await processNextIngestJob();
    assert.equal(body.visionConsent, true);
  } finally { mock.restoreAll(); }
});
