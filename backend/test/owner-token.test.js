import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { ownerTokenFor } from "../src/utils/vectorTokens.js";
import { UserProfile } from "../src/models/userprofile.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
import { Document } from "../src/models/document.models.js";
import { ragService } from "../src/services/rag.services.js";

afterEach(() => mock.restoreAll());

test("C1 owner token is stable, opaque, and domain separated", () => {
  const old = process.env.OWNER_TOKEN_SECRET;
  process.env.OWNER_TOKEN_SECRET = "unit-test-secret";
  try {
    const first = ownerTokenFor("mongo-user-id");
    assert.match(first, /^[a-f0-9]{64}$/);
    assert.equal(first, ownerTokenFor("mongo-user-id"));
    assert.notEqual(first, ownerTokenFor("another-user"));
    assert.ok(!first.includes("mongo-user-id"));
  } finally {
    if (old === undefined) delete process.env.OWNER_TOKEN_SECRET;
    else process.env.OWNER_TOKEN_SECRET = old;
  }
});

test("C1 resolves source filenames in MongoDB after vector retrieval", async () => {
  const old = process.env.OWNER_TOKEN_SECRET;
  process.env.OWNER_TOKEN_SECRET = "unit-test-secret";
  try {
    mock.method(UserProfile, "findOne", async () => null);
    mock.method(StudentDetails, "findOne", async () => null);
    mock.method(globalThis, "fetch", async () => ({
      ok: true,
      json: async () => ({ success: true, answer: "answer", sources: [
        { sourceKey: "random-key", filename: "", section: "Page 2", pageStart: 2 },
      ] }),
    }));
    mock.method(Document, "find", () => ({
      select: () => ({ lean: async () => [{ _id: "doc-1", vectorKey: "random-key", filename: "notes.pdf" }] }),
    }));
    const result = await ragService.query({ question: "q", sessionId: "s1", userId: "u1" });
    assert.deepEqual(result.sources, [{ filename: "notes.pdf", section: "Page 2", documentId: "doc-1", pageStart: 2 }]);
  } finally {
    if (old === undefined) delete process.env.OWNER_TOKEN_SECRET;
    else process.env.OWNER_TOKEN_SECRET = old;
  }
});

