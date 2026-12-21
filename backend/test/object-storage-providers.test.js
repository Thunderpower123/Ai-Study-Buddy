import assert from "node:assert/strict";
import { test } from "node:test";
import { objectStorage } from "../src/services/object-storage.service.js";

test("future R2 provider signs a direct PUT without contacting storage", async () => {
  const names = ["R2_ACCOUNT_ID", "R2_BUCKET_NAME", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"];
  const prior = Object.fromEntries(names.map(name => [name, process.env[name]]));
  Object.assign(process.env, {
    R2_ACCOUNT_ID: "test-account",
    R2_BUCKET_NAME: "test-bucket",
    R2_ACCESS_KEY_ID: "test-access",
    R2_SECRET_ACCESS_KEY: "test-secret",
  });
  try {
    const signed = await objectStorage.presignUpload("originals/test.pdf", "application/pdf", "r2");
    const url = new URL(signed.uploadUrl);
    assert.equal(signed.method, "PUT");
    assert.equal(signed.contentType, "application/pdf");
    assert.equal(url.hostname, "test-account.r2.cloudflarestorage.com");
    assert.ok(url.searchParams.has("X-Amz-Signature"));
    assert.ok(!signed.uploadUrl.includes("test-secret"));
  } finally {
    for (const name of names) {
      if (prior[name] === undefined) delete process.env[name];
      else process.env[name] = prior[name];
    }
  }
});
