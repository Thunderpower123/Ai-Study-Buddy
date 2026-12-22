import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import axios from "axios";
import { Document } from "../src/models/document.models.js";
import { IngestJob } from "../src/models/ingest-job.models.js";
import { Session } from "../src/models/session.models.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import { deleteDocument } from "../src/controllers/document.controller.js";

afterEach(() => mock.restoreAll());

async function run(storageFails = false, provider = "cloudinary") {
  const calls = [];
  let deletedProvider;
  const doc = {
    _id: "d1", sessionId: { toString: () => "s1" }, vectorKey: "random-vector-key",
    storageKey: "originals/random-key.pdf", storageProvider: provider, fileSize: 100,
    deleteOne: async () => { calls.push("mongo"); },
  };
  mock.method(Document, "findById", async () => doc);
  mock.method(IngestJob, "updateOne", async () => ({ modifiedCount: 0 }));
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  mock.method(axios, "post", async () => { calls.push("vectors"); });
  mock.method(objectStorage, "deleteOriginal", async (_key, selectedProvider) => {
    deletedProvider = selectedProvider;
    if (storageFails) throw new Error("Cloudinary unavailable");
    calls.push("object");
  });
  let released;
  mock.method(Session, "updateOne", async (_query, update) => { released = update.$inc; calls.push("quota"); });
  const res = { status() { return this; }, json() { calls.push("response"); return this; } };
  let error;
  await deleteDocument({ params: { id: "d1" }, user: { _id: "u1" } }, res, e => { error = e; });
  await new Promise(resolve => setImmediate(resolve));
  return { calls, error, deletedProvider, released };
}

test("C2 document deletion removes vectors and original before releasing quota", async () => {
  const { calls, error, released } = await run();
  assert.equal(error, undefined);
  assert.deepEqual(calls, ["vectors", "object", "mongo", "quota", "response"]);
  assert.deepEqual(released, { storageBytes: -100, storageFileCount: -1 });
});

test("C2 storage deletion failure leaves the document and reservation", async () => {
  const { calls, error } = await run(true);
  assert.equal(error.statusCode, 502);
  assert.deepEqual(calls, ["vectors"]);
});

test("C2 deletes an R2 original with its recorded provider after switching the default", async () => {
  const { error, deletedProvider } = await run(false, "r2");
  assert.equal(error, undefined);
  assert.equal(deletedProvider, "r2");
});
