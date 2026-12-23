import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Document } from "../src/models/document.models.js";
import { objectStorage } from "../src/services/object-storage.service.js";
import { openOriginal } from "../src/controllers/document.controller.js";

afterEach(() => mock.restoreAll());

test("C24 redirects an owned PDF citation to a short-lived page URL", async () => {
  mock.method(Document, "findOne", async () => ({
    fileType: "pdf", status: "ready", storageKey: "originals/test.pdf", storageProvider: "r2",
  }));
  mock.method(objectStorage, "presignDownload", async () => "https://example.test/signed.pdf?token=opaque");
  let location;
  const res = { redirect(code, url) { location = { code, url }; } };
  let error;
  await openOriginal({ params: { id: "507f1f77bcf86cd799439011" }, query: { page: "12" },
    user: { _id: "user" } }, res, e => { error = e; });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(error, undefined);
  assert.deepEqual(location, { code: 302, url: "https://example.test/signed.pdf?token=opaque#page=12" });
});
