import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Message } from "../src/models/message.models.js";
import { Session } from "../src/models/session.models.js";
import { ragService } from "../src/services/rag.services.js";
import { sendMessage } from "../src/controllers/chat.controller.js";

process.env.OWNER_TOKEN_SECRET ||= "unit-test-secret";
delete process.env.UPSTASH_REDIS_REST_URL; // memory path only

afterEach(() => mock.restoreAll());

async function send(content, userId) {
    const req = { params: { sessionId: "s1" }, body: { content }, user: { _id: userId } };
    const res = { status: () => res, json: () => res };
    let err;
    await sendMessage(req, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));
    return err;
}

function stubDb() {
    const session = { title: "Old", lastMode: "grounded", save: async () => {} };
    mock.method(Session, "findOne", async () => session);
    mock.method(Message, "find", () => ({ sort: () => ({ limit: async () => [] }) }));
    mock.method(Message, "create", async (doc) => ({ _id: "m1", ...doc }));
}

test("an over-long question is rejected before the database or the model", async () => {
    const find = mock.method(Session, "findOne", async () => assert.fail("database reached"));
    const query = mock.method(ragService, "query", async () => assert.fail("model reached"));
    const err = await send("x".repeat(8001), "long-user");
    assert.equal(err.statusCode, 400);
    assert.equal(find.mock.callCount() + query.mock.callCount(), 0);
});

test("over the daily limit returns 429 without calling the model", async () => {
    process.env.QUESTIONS_PER_DAY = "1";
    stubDb();
    const query = mock.method(ragService, "query", async () => ({ answer: "a", mode: "grounded" }));
    assert.equal(await send("Explain Fourier transforms", "limit-user"), undefined);
    const err = await send("Explain Laplace transforms", "limit-user");
    assert.equal(err.statusCode, 429);
    assert.equal(query.mock.callCount(), 1);
});
