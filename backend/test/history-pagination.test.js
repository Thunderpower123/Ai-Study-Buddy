import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { Message } from "../src/models/message.models.js";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { getChatHistory } from "../src/controllers/chat.controller.js";

afterEach(() => mock.restoreAll());

// F16: the hot lookups are indexed and chat history is loaded in pages.

const hasIndex = (model, fields) =>
    model.schema.indexes().some(([f]) => JSON.stringify(f) === JSON.stringify(fields));

test("Message is indexed on sessionId + _id (history reads and cascade deletes)", () => {
    assert.ok(hasIndex(Message, { sessionId: 1, _id: 1 }));
});

test("Session is indexed on userId + createdAt desc (session list)", () => {
    assert.ok(hasIndex(Session, { userId: 1, createdAt: -1 }));
});

test("Document is indexed on sessionId (document list and cascade deletes)", () => {
    assert.ok(hasIndex(Document, { sessionId: 1 }));
});

function stubHistory(rows) {
    mock.method(Session, "findOne", async () => ({ _id: "s1" }));
    const seen = {};
    mock.method(Message, "find", (filter) => {
        seen.filter = filter;
        return {
            sort: (sort) => {
                seen.sort = sort;
                return { limit: (n) => { seen.limit = n; return Promise.resolve(rows.slice(0, n)); } };
            },
        };
    });
    return seen;
}

async function call(query) {
    const out = {};
    const res = { status(c) { out.status = c; return this; }, json(b) { out.body = b; return this; } };
    let err;
    await getChatHistory({ params: { sessionId: "s1" }, query, user: { _id: "u1" } }, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));
    return { out, err };
}

test("history returns the newest page in chronological order with a cursor", async () => {
    const seen = stubHistory([{ _id: "m5" }, { _id: "m4" }, { _id: "m3" }, { _id: "m2" }]);
    const { out } = await call({ limit: "3" });
    assert.deepEqual(seen.sort, { _id: -1 });
    assert.equal(seen.limit, 4); // limit + 1 to detect more
    assert.deepEqual(out.body.data.map((m) => m._id), ["m3", "m4", "m5"]);
    assert.equal(out.body.hasMore, true);
    assert.equal(out.body.nextCursor, "m3");
});

test("history without more pages has no cursor", async () => {
    stubHistory([{ _id: "m2" }, { _id: "m1" }]);
    const { out } = await call({});
    assert.deepEqual(out.body.data.map((m) => m._id), ["m1", "m2"]);
    assert.equal(out.body.hasMore, false);
    assert.equal(out.body.nextCursor, null);
});

test("limit is clamped to 100 and the before cursor filters by _id", async () => {
    const seen = stubHistory([]);
    await call({ limit: "9999", before: "507f1f77bcf86cd799439011" });
    assert.equal(seen.limit, 101);
    assert.deepEqual(seen.filter, { sessionId: "s1", _id: { $lt: "507f1f77bcf86cd799439011" } });
});

test("a malformed before cursor is a 400", async () => {
    stubHistory([]);
    const { err } = await call({ before: "nope" });
    assert.equal(err.statusCode, 400);
});
