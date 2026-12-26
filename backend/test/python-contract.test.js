import { test, mock, afterEach } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";
import axios from "axios";
import { UserProfile } from "../src/models/userprofile.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
import { ragService } from "../src/services/rag.services.js";
import { ingestDocument } from "../src/services/ingest.service.js";
process.env.OWNER_TOKEN_SECRET ||= "contract-test-secret-with-32-bytes";
afterEach(() => mock.restoreAll());
test("C29 real Node query/ingest payloads validate in Python and responses map back", async () => {
    let query, ingest;
    mock.method(UserProfile, "findOne", async () => null);
    mock.method(StudentDetails, "findOne", async () => null);
    mock.method(globalThis, "fetch", async (_url, options) => {
        query = JSON.parse(options.body);
        return { ok: true, json: async () => ({ success: true, answer: "Contract answer", mode: "grounded", sources: [], confidence: "low" }) };
    });
    mock.method(axios, "post", async (_url, body) => {
        ingest = JSON.parse(JSON.stringify(body));
        return { data: { success: true, chunks_stored: 2, page_count: 1 } };
    });
    const answer = await ragService.query({ question: "Explain a transformer", sessionId: "a".repeat(24), userId: "b".repeat(24), mode: "extended" });
    const result = await ingestDocument({ downloadUrl: "https://example.invalid/file.txt", filename: "file.txt", mimetype: "text/plain", sessionId: "a".repeat(24), documentId: "doc-key", owner: query.owner, visionConsent: false });
    const python = process.env.PYTHON_EXECUTABLE || path.resolve("../client/venv/Scripts/python.exe");
    const contract = spawnSync(python, ["-B", "../client/scripts/validate_contract.py"], {
        input: JSON.stringify({ query, ingest, delete: { sessionId: ingest.sessionId, documentId: ingest.documentId }, namespace: { sessionId: ingest.sessionId } }), encoding: "utf8", windowsHide: true,
    });
    assert.equal(contract.status, 0, contract.stderr);
    const expected = JSON.parse(contract.stdout);
    assert.equal(answer.answer, expected.query.answer);
    assert.equal(result.chunks, expected.ingest.chunks_stored);
    assert.equal(query.mode, "general");
});
