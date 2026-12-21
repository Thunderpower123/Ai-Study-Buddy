import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Document } from "../src/models/document.models.js";
import { Session } from "../src/models/session.models.js";
import { uploadDocument } from "../src/controllers/document.controller.js";
import { MAX_FILES, MAX_FILE_BYTES, MAX_SESSION_STORAGE_BYTES, validateUploadBytes, validateUploadIntent } from "../src/services/upload-validation.js";

afterEach(() => mock.restoreAll());

const pdf = (bytes, name = "notes.pdf") => ({
  originalname: name,
  mimetype: "application/pdf",
  size: bytes.length,
  buffer: bytes,
});

test("C4 rejects a PDF MIME label with non-PDF bytes", () => {
  assert.throws(() => validateUploadBytes(pdf(Buffer.from("not a pdf"))),
    (error) => error.statusCode === 422 && /signature/i.test(error.message));
});

test("C4 accepts a PDF header and rejects a mismatched extension", () => {
  const bytes = Buffer.from("%PDF-1.7\nbody");
  assert.equal(validateUploadBytes(pdf(bytes)).fileType, "pdf");
  assert.throws(() => validateUploadBytes(pdf(bytes, "notes.txt")),
    (error) => error.statusCode === 422);
});

test("C4 rejects zero-byte files and files over 150 MiB", () => {
  assert.throws(() => validateUploadBytes(pdf(Buffer.alloc(0))),
    (error) => error.statusCode === 422);
  assert.throws(() => validateUploadBytes(pdf(Buffer.alloc(150 * 1024 * 1024 + 1))),
    (error) => error.statusCode === 413);
});

test("C4 rejects binary data labeled as text", () => {
  const bytes = Buffer.from([0, 1, 2, 3]);
  assert.throws(() => validateUploadBytes({
    originalname: "notes.txt", mimetype: "text/plain", size: bytes.length, buffer: bytes,
  }), (error) => error.statusCode === 422);
});

test("C4 uses the agreed 25-file, 150 MB, 1 GB session limits", () => {
  assert.equal(MAX_FILES, 25);
  assert.equal(MAX_FILE_BYTES, 150 * 1024 * 1024);
  assert.equal(MAX_SESSION_STORAGE_BYTES, 1024 * 1024 * 1024);
});

test("C2 upload intent rejects an oversized or mismatched file before signing", () => {
  assert.throws(() => validateUploadIntent({
    originalname: "notes.pdf", mimetype: "application/pdf", size: MAX_FILE_BYTES + 1,
  }), (error) => error.statusCode === 413);
  assert.throws(() => validateUploadIntent({
    originalname: "notes.txt", mimetype: "application/pdf", size: 100,
  }), (error) => error.statusCode === 422);
});

test("C4 rejects a session over quota before creating a document", async () => {
  mock.method(Session, "findOne", async () => ({ _id: "s1" }));
  mock.method(Document, "aggregate", async () => [{ bytes: MAX_SESSION_STORAGE_BYTES }]);
  mock.method(Document, "create", async () => assert.fail("must not create a document"));
  const bytes = Buffer.from("%PDF-1.7\nbody");
  let error;
  await uploadDocument({
    params: { id: "s1" }, user: { _id: "u1" }, files: [pdf(bytes)],
  }, { status: () => assert.fail("must not succeed") }, (e) => { error = e; });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(error?.statusCode, 413);
});
