import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import axios from "axios";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { Message } from "../src/models/message.models.js";
import { deleteSession } from "../src/controllers/session.controller.js";
import { objectStorage } from "../src/services/object-storage.service.js";

afterEach(() => mock.restoreAll());

// F9: if the vector cleanup fails, nothing is deleted in MongoDB, so the delete can be retried.

function setup({ pineconeFails, originals = [], storageFails = false }) {
    const calls = [];
    mock.method(console, "error", () => {});
    mock.method(Session, "findOne", async () => ({ _id: "s1" }));
    mock.method(axios, "post", async () => {
        if (pineconeFails) throw new Error("Request failed with status code 502");
        calls.push("namespace");
        return { data: { success: true } };
    });
    mock.method(Document, "deleteMany", async () => { calls.push("documents"); });
    mock.method(Document, "find", () => ({ select: () => ({ lean: async () => originals }) }));
    mock.method(objectStorage, "deleteOriginal", async () => {
        if (storageFails) throw new Error("Cloudinary unavailable");
        calls.push("object");
    });
    mock.method(Message, "deleteMany", async () => { calls.push("messages"); });
    mock.method(Session, "findByIdAndDelete", async () => { calls.push("session"); });
    return calls;
}

async function call() {
    const out = {};
    const res = { status(c) { out.status = c; return this; }, json(b) { out.body = b; return this; } };
    let err;
    await deleteSession({ params: { id: "s1" }, user: { _id: "u1" } }, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));
    return { out, err };
}

test("a failed vector cleanup aborts with 502 and deletes nothing in MongoDB", async () => {
    const calls = setup({ pineconeFails: true });
    const { out, err } = await call();
    assert.equal(err.statusCode, 502);
    assert.deepEqual(calls, []);
    assert.equal(out.status, undefined);
});

test("success deletes vectors first, then documents and messages, and the session row last", async () => {
    const calls = setup({ pineconeFails: false });
    const { out, err } = await call();
    assert.equal(err, undefined);
    assert.deepEqual(calls, ["namespace", "documents", "messages", "session"]);
    assert.equal(out.status, 200);
});

test("C2 removes Cloudinary originals before Mongo rows", async () => {
    const calls = setup({ pineconeFails: false, originals: [{ storageKey: "originals/random" }] });
    const { err } = await call();
    assert.equal(err, undefined);
    assert.deepEqual(calls, ["namespace", "object", "documents", "messages", "session"]);
});

test("C2 retains Mongo rows when Cloudinary deletion fails", async () => {
    const calls = setup({ pineconeFails: false, originals: [{ storageKey: "originals/random" }], storageFails: true });
    const { err } = await call();
    assert.equal(err.statusCode, 502);
    assert.deepEqual(calls, ["namespace"]);
});
