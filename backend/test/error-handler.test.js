import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import mongoose from "mongoose";
import { ApiError } from "../src/utils/ApiError.js";
import { errorHandler, requestId } from "../src/middleware/errorHandler.js";

afterEach(() => mock.restoreAll());

// F17 + F27: the global handler must not leak internals, and bad ids must be 400, not 500.

function run(err, req = {}) {
    mock.method(console, "error", () => {});
    const out = { headers: {} };
    const res = {
        headersSent: false,
        status(code) { out.status = code; return this; },
        json(body) { out.body = body; return this; },
    };
    errorHandler(err, { id: "req-123", method: "GET", originalUrl: "/api/x", ...req }, res, (e) => (out.next = e));
    return out;
}

test("F17: unexpected error returns a generic message plus the request id, no internals", () => {
    const out = run(new Error("connect ECONNREFUSED 10.0.0.5:8001 secret-detail"));
    assert.equal(out.status, 500);
    assert.equal(out.body.requestId, "req-123");
    assert.ok(!out.body.message.includes("ECONNREFUSED"));
    assert.ok(!out.body.message.includes("secret-detail"));
    assert.equal(out.body.stack, undefined);
});

test("F17: an authored ApiError keeps its status and message", () => {
    const out = run(new ApiError(404, "Session not found"));
    assert.equal(out.status, 404);
    assert.equal(out.body.message, "Session not found");
    assert.equal(out.body.requestId, "req-123");
});

test("F27: a Mongoose CastError (malformed id in the URL) is a 400, not a 500", () => {
    const out = run(new mongoose.Error.CastError("ObjectId", "not-an-id", "_id"));
    assert.equal(out.status, 400);
    assert.ok(!out.body.message.includes("not-an-id"));
});

test("F27: malformed JSON body is a 400", () => {
    const err = Object.assign(new SyntaxError("Unexpected token } in JSON at position 9"), { type: "entity.parse.failed" });
    const out = run(err);
    assert.equal(out.status, 400);
    assert.ok(!out.body.message.includes("position 9"));
});

test("requestId middleware sets req.id and the X-Request-Id header", () => {
    const req = {};
    const headers = {};
    let called = false;
    requestId(req, { set: (k, v) => (headers[k] = v) }, () => (called = true));
    assert.ok(req.id && typeof req.id === "string");
    assert.equal(headers["X-Request-Id"], req.id);
    assert.ok(called);
});
