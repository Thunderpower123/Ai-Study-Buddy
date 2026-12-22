import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { IngestJob } from "../src/models/ingest-job.models.js";
import { Document } from "../src/models/document.models.js";
import { processNextIngestJob } from "../src/services/ingest-worker.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import axios from "axios";

test("worker reclaims an expired lease after a crash", async () => {
  let claimFilter;
  mock.method(IngestJob, "find", () => ({ select: () => ({ lean: async () => [] }) }));
  mock.method(IngestJob, "findOneAndUpdate", async (filter) => {
    claimFilter = filter;
    return { _id: "job-1", documentId: "deleted-doc" };
  });
  mock.method(Document, "findById", async () => null);
  mock.method(IngestJob, "deleteOne", async () => ({ deletedCount: 1 }));
  try {
    assert.equal(await processNextIngestJob(), true);
    assert.equal(claimFilter.$or[1].status, "processing");
    assert.ok(claimFilter.$or[1].leaseUntil.$lt instanceof Date);
  } finally { mock.restoreAll(); }
});

test("worker renews its lease during a long ingest and stops renewing afterward", async () => {
  process.env.OWNER_TOKEN_SECRET ||= "test-secret";
  let tick, cleared = false, renewed = false;
  const doc = { _id: "d", sessionId: "s", userId: "u", filename: "long.pdf", fileType: "pdf",
    vectorKey: "v", storageKey: "k", save: async () => {} };
  mock.method(globalThis, "setInterval", cb => { tick = cb; return { unref() {} }; });
  mock.method(globalThis, "clearInterval", () => { cleared = true; });
  mock.method(objectStorage, "presignDownload", async () => "http://signed");
  mock.method(IngestJob, "find", () => ({ select: () => ({ lean: async () => [] }) }));
  mock.method(IngestJob, "findOneAndUpdate", async () => ({ _id: "j", documentId: "d", attempts: 1 }));
  mock.method(IngestJob, "findById", async () => ({ status: "processing" }));
  mock.method(IngestJob, "updateOne", async (_filter, update) => {
    if (update.$set?.leaseUntil instanceof Date) renewed = true;
  });
  mock.method(Document, "findById", async () => doc);
  mock.method(Document, "exists", async () => true);
  mock.method(Document, "updateOne", async () => ({}));
  mock.method(Document, "distinct", async () => []);
  mock.method(axios, "post", async () => {
    await tick();
    return { data: { success: true, chunks_stored: 1 } };
  });
  try {
    await processNextIngestJob();
    assert.equal(renewed, true);
    assert.equal(cleared, true);
  } finally { mock.restoreAll(); }
});
