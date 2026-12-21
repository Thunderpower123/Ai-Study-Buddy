import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import axios from "axios";
import { Document } from "../src/models/document.models.js";
import { Session } from "../src/models/session.models.js";
import { uploadDocument } from "../src/controllers/document.controller.js";

process.env.OWNER_TOKEN_SECRET ||= "unit-test-secret";

afterEach(() => mock.restoreAll());

// F23: a zero-text file is rejected with the reason; no Document row is left behind.

test("zero-text upload deletes the row and returns the reason", async () => {
    mock.method(Session, "findOne", async () => ({ _id: "s1" }));
    mock.method(Document, "aggregate", async () => []);
    let deleted = 0;
    const doc = {
        _id: { toString: () => "d1" },
        save: async () => assert.fail("must not save a document with no vectors"),
        deleteOne: async () => { deleted += 1; },
    };
    mock.method(Document, "create", async () => doc);
    const reason = "No readable text found in this file. Scanned or image-only files are not supported yet.";
    mock.method(axios, "post", async () => {
        const err = new Error("Request failed with status code 422");
        err.response = { status: 422, data: { detail: reason } };
        throw err;
    });
    mock.method(console, "error", () => {});

    const req = {
        params: { id: "s1" },
        user: { _id: "u1" },
        files: [{ originalname: "scan.pdf", mimetype: "application/pdf", size: 9, buffer: Buffer.from("%PDF-1.7\n") }],
    };
    const res = { status: () => assert.fail("must not respond with success"), json: () => assert.fail() };
    let err;
    await uploadDocument(req, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));

    assert.equal(deleted, 1);
    assert.equal(err.statusCode, 422);
    assert.ok(err.message.includes("No readable text found"));
});
