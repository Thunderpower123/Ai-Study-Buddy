import assert from "node:assert/strict";
import { test } from "node:test";
import { documentStatus, hasActiveIngestion } from "../src/utils/documentStatus.js";

test("document status is readable for every ingestion state", () => {
  assert.equal(documentStatus({ status: "uploading" }).label, "Uploading");
  assert.equal(documentStatus({ status: "pending" }).label, "Queued");
  assert.equal(documentStatus({ status: "processing" }).label, "Processing");
  assert.equal(documentStatus({ status: "ready" }).label, "Ready");
  assert.equal(documentStatus({ status: "failed", error: "No readable text" }).label, "Failed");
  assert.equal(documentStatus({ status: "failed", error: "No readable text" }).detail, "No readable text");
});

test("polling continues only while ingestion can change", () => {
  assert.equal(hasActiveIngestion([{ status: "pending" }]), true);
  assert.equal(hasActiveIngestion([{ status: "processing" }]), true);
  assert.equal(hasActiveIngestion([{ status: "ready" }, { status: "failed" }]), false);
});
