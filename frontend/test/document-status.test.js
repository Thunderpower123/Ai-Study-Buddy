import assert from "node:assert/strict";
import { test } from "node:test";
import { documentStatus, hasActiveIngestion, visionUsageText } from "../src/utils/documentStatus.js";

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

test("ready opt-in vision document reports page, token and cost usage", () => {
  const label = visionUsageText({ status: "ready", visionStats: {
    pages_vision: 20, pages_scanned: 20, input_tokens: 42000,
    output_tokens: 6000, estimated_cost_usd: 0.0072,
    pages_failed_vision: 0, pages_skipped_budget: 0,
  }});
  assert.match(label, /20\/20 scanned pages/);
  assert.match(label, /42,000 input/);
  assert.match(label, /6,000 output/);
  assert.match(label, /\$0\.0072/);
  assert.match(label, /review handwritten equations/i);
});
