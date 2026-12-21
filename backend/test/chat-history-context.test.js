import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Message } from "../src/models/message.models.js";
import { Session } from "../src/models/session.models.js";
import { UserProfile } from "../src/models/userprofile.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
import { ragService } from "../src/services/rag.services.js";
import { sendMessage } from "../src/controllers/chat.controller.js";
import { ownerTokenFor } from "../src/utils/vectorTokens.js";

process.env.OWNER_TOKEN_SECRET ||= "unit-test-secret";

afterEach(() => mock.restoreAll());

// F7: Node sends the last messages BEFORE the new one, so Python can rehydrate an expired Redis cache.

test("sendMessage passes the previous messages (oldest first, not the new one) to the RAG service", async () => {
    mock.method(Session, "findOne", async () => ({ title: "Old", lastMode: "grounded", save: async () => {} }));
    // The DB query returns newest first, as the controller asks for.
    const newestFirst = [
        { role: "assistant", content: "a2" },
        { role: "user", content: "q2" },
        { role: "assistant", content: "a1" },
        { role: "user", content: "q1" },
    ];
    let limitUsed;
    mock.method(Message, "find", () => ({ sort: () => ({ limit: async (n) => { limitUsed = n; return [...newestFirst]; } }) }));
    mock.method(Message, "create", async (doc) => ({ _id: `id-${doc.role}`, ...doc }));
    let sent;
    mock.method(ragService, "query", async (args) => {
        sent = args;
        return { answer: "ok", sources: [], confidence: "high", mode: "grounded" };
    });

    const req = { params: { sessionId: "s1" }, body: { content: "q3" }, user: { _id: "u1" } };
    const res = { status() { return this; }, json() { return this; } };
    await sendMessage(req, res, (e) => assert.fail(e));
    await new Promise((r) => setImmediate(r));

    assert.equal(limitUsed, 6);
    assert.deepEqual(sent.history, [
        { role: "user", content: "q1" },
        { role: "assistant", content: "a1" },
        { role: "user", content: "q2" },
        { role: "assistant", content: "a2" },
    ]);
    assert.equal(sent.question, "q3");
});

test("ragService.query includes the history in the body sent to Python", async () => {
    mock.method(UserProfile, "findOne", async () => null);
    mock.method(StudentDetails, "findOne", async () => null);
    let body;
    mock.method(globalThis, "fetch", async (_url, opts) => {
        body = JSON.parse(opts.body);
        return { ok: true, json: async () => ({ success: true, answer: "ok" }) };
    });
    const history = [{ role: "user", content: "q1" }, { role: "assistant", content: "a1" }];
    await ragService.query({ question: "q2", sessionId: "s1", userId: "u1", history });
    assert.deepEqual(body.history, history);
    assert.equal(body.owner, ownerTokenFor("u1"));
    assert.equal(JSON.stringify(body).includes('"userId":"u1"'), false);
});
