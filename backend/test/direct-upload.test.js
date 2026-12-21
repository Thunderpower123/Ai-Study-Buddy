import assert from "node:assert/strict";
import { test, mock, beforeEach, afterEach } from "node:test";
import axios from "axios";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import { requestUploadUrl, completeUpload, uploadLimits } from "../src/controllers/direct-upload.controller.js";
import { ownerTokenFor } from "../src/utils/vectorTokens.js";

let previousProvider;
beforeEach(() => {
  previousProvider = process.env.STORAGE_PROVIDER;
  process.env.STORAGE_PROVIDER = "cloudinary";
  mock.method(Document, "aggregate", async () => []);
});
afterEach(() => {
  mock.restoreAll();
  if (previousProvider === undefined) delete process.env.STORAGE_PROVIDER;
  else process.env.STORAGE_PROVIDER = previousProvider;
});

async function call(handler, req) {
  const out = {};
  const res = { status(code) { out.status = code; return this; }, json(body) { out.body = body; return this; } };
  let error;
  await handler(req, res, (err) => { error = err; });
  await new Promise(resolve => setImmediate(resolve));
  return { ...out, error };
}

test("C2 signs a private Cloudinary upload without receiving bytes and reserves quota atomically", async () => {
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  let reservation;
  mock.method(Session, "findOneAndUpdate", async (query, update) => {
    reservation = { query, update };
    return { _id: "s1" };
  });
  let created;
  mock.method(Document, "create", async (data) => {
    created = data;
    return { _id: "d1", ...data };
  });
  mock.method(objectStorage, "newStorageKey", () => "originals/random-key.pdf");
  mock.method(objectStorage, "presignUpload", async () => ({
    method: "POST",
    uploadUrl: "https://api.cloudinary.com/v1_1/test/raw/upload",
    fields: { public_id: "originals/random-key.pdf", type: "private", signature: "signed" },
  }));
  const size = 1024;
  const result = await call(requestUploadUrl, {
    params: { id: "s1" }, user: { _id: "u1" },
    body: { filename: "notes.pdf", mimetype: "application/pdf", size },
  });
  assert.equal(result.error, undefined);
  assert.equal(result.status, 201);
  assert.equal(reservation.update.$inc.storageBytes, size);
  assert.equal(reservation.update.$inc.storageFileCount, 1);
  assert.equal(reservation.query.$expr.$and[1].$lt[1], 25);
  assert.equal(created.storageKey, "originals/random-key.pdf");
  assert.equal(created.storageProvider, "cloudinary");
  assert.equal(created.fileSize, size);
  assert.equal(result.body.data.uploadUrl, "https://api.cloudinary.com/v1_1/test/raw/upload");
  assert.equal(result.body.data.fields.type, "private");
  assert.equal(result.body.data.fields.signature, "signed");
});

test("C2 quota failure issues no Cloudinary signature or document", async () => {
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  mock.method(Session, "findOneAndUpdate", async () => null);
  mock.method(Document, "create", async () => assert.fail("no document expected"));
  mock.method(objectStorage, "presignUpload", async () => assert.fail("no URL expected"));
  const result = await call(requestUploadUrl, {
    params: { id: "s1" }, user: { _id: "u1" },
    body: { filename: "notes.pdf", mimetype: "application/pdf", size: 1 },
  });
  assert.equal(result.error?.statusCode, 413);
});

test("C2 rejects an unknown provider before reserving quota", async () => {
  process.env.STORAGE_PROVIDER = "other";
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  mock.method(Session, "findOneAndUpdate", async () => assert.fail("no reservation expected"));
  const result = await call(requestUploadUrl, {
    params: { id: "s1" }, user: { _id: "u1" },
    body: { filename: "notes.pdf", mimetype: "application/pdf", size: 100 },
  });
  assert.equal(result.error?.statusCode, 503);
});

test("C2 reports the active provider limit to the browser", async () => {
  process.env.STORAGE_PROVIDER = "cloudinary";
  const cloudinary = await call(uploadLimits, {});
  assert.equal(cloudinary.body.data.maxFileBytes, 10_000_000);
  process.env.STORAGE_PROVIDER = "r2";
  const r2 = await call(uploadLimits, {});
  assert.equal(r2.body.data.maxFileBytes, 150 * 1024 * 1024);
});

test("C2 keeps the R2 signing path and its 150 MB app ceiling", async () => {
  process.env.STORAGE_PROVIDER = "r2";
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  mock.method(Session, "findOneAndUpdate", async () => ({ _id: "s1" }));
  let created;
  mock.method(Document, "create", async data => { created = data; return { _id: "d1", ...data }; });
  mock.method(objectStorage, "newStorageKey", () => "originals/random-key.pdf");
  mock.method(objectStorage, "presignUpload", async () => ({ method: "PUT", uploadUrl: "https://example.invalid/r2" }));
  const result = await call(requestUploadUrl, {
    params: { id: "s1" }, user: { _id: "u1" },
    body: { filename: "notes.pdf", mimetype: "application/pdf", size: 20_000_000 },
  });
  assert.equal(result.error, undefined);
  assert.equal(created.storageProvider, "r2");
  assert.equal(result.body.data.method, "PUT");
});

test("C2 rejects files above the configured Cloudinary raw limit before reserving quota", async () => {
  const old = process.env.CLOUDINARY_MAX_RAW_MB;
  process.env.CLOUDINARY_MAX_RAW_MB = "10";
  try {
    mock.method(Session, "findOne", async () => ({ _id: "s1" }));
    mock.method(Session, "findOneAndUpdate", async () => assert.fail("no reservation expected"));
    const result = await call(requestUploadUrl, {
      params: { id: "s1" }, user: { _id: "u1" },
      body: { filename: "notes.pdf", mimetype: "application/pdf", size: 11_000_000 },
    });
    assert.equal(result.error?.statusCode, 413);
    assert.match(result.error?.message || "", /Cloudinary raw file limit/);
  } finally {
    if (old === undefined) delete process.env.CLOUDINARY_MAX_RAW_MB;
    else process.env.CLOUDINARY_MAX_RAW_MB = old;
  }
});

test("C2 completion verifies the private Cloudinary asset and sends only a signed GET URL to Python", async () => {
  const old = process.env.OWNER_TOKEN_SECRET;
  process.env.OWNER_TOKEN_SECRET = "unit-test-secret";
  try {
    const doc = {
      _id: "d1", userId: "u1", sessionId: { toString: () => "s1" },
      status: "uploading", storageKey: "originals/random-key.pdf", vectorKey: "vector-random-key",
      storageProvider: "cloudinary", fileSize: 1024, filename: "notes.pdf", fileType: "pdf", save: async () => {},
    };
    mock.method(Document, "findOne", async () => doc);
    mock.method(objectStorage, "inspectOriginal", async () => ({
      size: 1024, key: "originals/random-key.pdf", resourceType: "raw", deliveryType: "private",
    }));
    mock.method(objectStorage, "presignDownload", async () => "https://example.invalid/get-signed");
    let payload;
    mock.method(axios, "post", async (_url, body) => {
      payload = body;
      return { data: { success: true, chunks_stored: 2, page_count: 1, content_hash: "hash" } };
    });
    const result = await call(completeUpload, {
      params: { id: "d1" }, user: { _id: "u1" },
    });
    assert.equal(result.error, undefined);
    assert.equal(result.status, 200);
    assert.equal(payload.downloadUrl, "https://example.invalid/get-signed");
    assert.equal(payload.file_b64, undefined);
    assert.equal(payload.documentId, "vector-random-key");
    assert.equal(payload.owner, ownerTokenFor("u1"));
    assert.equal(doc.status, "ready");
  } finally {
    if (old === undefined) delete process.env.OWNER_TOKEN_SECRET;
    else process.env.OWNER_TOKEN_SECRET = old;
  }
});
