import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Message } from "../src/models/message.models.js";
import { Session } from "../src/models/session.models.js";
import { UserProfile } from "../src/models/userprofile.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
import { ragService } from "../src/services/rag.services.js";
import { sendMessage } from "../src/controllers/chat.controller.js";

process.env.OWNER_TOKEN_SECRET ||= "unit-test-secret";

afterEach(() => mock.restoreAll());

// F2: a failed pipeline must not be saved as an assistant message.

test("ragService rejects when Python reports success:false", async () => {
    mock.method(UserProfile, "findOne", async () => null);
    mock.method(StudentDetails, "findOne", async () => null);
    mock.method(globalThis, "fetch", async () => ({
        ok: true,
        json: async () => ({ success: false, answer: "Something went wrong while processing your request." }),
    }));
    await assert.rejects(() => ragService.query({ question: "q", sessionId: "s1", userId: "u1" }));
});

test("failed pipeline saves no assistant message, removes the user message, returns 502", async () => {
    const session = { title: "Old", lastMode: "grounded", save: async () => {} };
    mock.method(Session, "findOne", async () => session);
    mock.method(Message, "find", () => ({ sort: () => ({ limit: async () => [] }) }));
    const created = [];
    mock.method(Message, "create", async (doc) => {
        created.push(doc);
        return { _id: "u-msg-1", ...doc };
    });
    const deleted = [];
    mock.method(Message, "deleteOne", async (filter) => {
        deleted.push(filter);
        return { deletedCount: 1 };
    });
    mock.method(ragService, "query", async () => {
        throw new Error("Python client /query failed (502): boom");
    });

    const req = { params: { sessionId: "s1" }, body: { content: "Explain Fourier transforms" }, user: { _id: "u1" } };
    const res = { status: () => assert.fail("must not respond with success"), json: () => assert.fail() };
    let err;
    await sendMessage(req, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));

    assert.equal(created.filter((m) => m.role === "assistant").length, 0);
    assert.deepEqual(deleted, [{ _id: "u-msg-1" }]);
    assert.equal(err.statusCode, 502);
    assert.ok(!err.message.includes("boom"));
});
