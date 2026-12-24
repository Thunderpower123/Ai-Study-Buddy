import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import axios from "axios";
import { User } from "../src/models/user.models.js";
import { Session } from "../src/models/session.models.js";
import { Document } from "../src/models/document.models.js";
import { Message } from "../src/models/message.models.js";
import { UserProfile } from "../src/models/userprofile.models.js";
import { StudentDetails } from "../src/models/studentdetails.models.js";
import { EmailToken } from "../src/models/email-token.models.js";
import { AuthSession } from "../src/models/auth-session.models.js";
import { deleteAccount } from "../src/controllers/account.controller.js";

afterEach(() => mock.restoreAll());

function setup({ vectorsFail = false } = {}) {
    const calls = [];
    const log = (name) => async () => { calls.push(name); };
    mock.method(console, "error", () => {});
    mock.method(User, "findById", async () => ({ _id: "u1", password: "hash", isPasswordCorrect: async (p) => p === "right" }));
    mock.method(AuthSession, "updateMany", log("revoke-others"));
    mock.method(Session, "find", () => ({ select: () => ({ lean: async () => [{ _id: "s1" }] }) }));
    mock.method(Document, "find", () => ({ select: () => ({ lean: async () => [] }) }));
    mock.method(axios, "post", async () => {
        if (vectorsFail) throw new Error("502");
        calls.push("vectors");
    });
    mock.method(Document, "deleteMany", log("documents"));
    mock.method(Message, "deleteMany", log("messages"));
    mock.method(Session, "findByIdAndDelete", log("session"));
    mock.method(UserProfile, "deleteMany", log("profile"));
    mock.method(StudentDetails, "deleteMany", log("student"));
    mock.method(EmailToken, "deleteMany", log("tokens"));
    mock.method(AuthSession, "deleteMany", log("devices"));
    mock.method(User, "findByIdAndDelete", log("user"));
    return calls;
}

async function call(body) {
    const out = {};
    const res = { clearCookie() { return this; }, status(c) { out.status = c; return this; }, json() { return this; } };
    let err;
    await deleteAccount({ body, user: { _id: "u1" }, sessionId: "sid" }, res, (e) => (err = e));
    await new Promise((r) => setImmediate(r));
    return { out, err };
}

test("a wrong or missing password deletes nothing", async () => {
    const calls = setup();
    for (const body of [{ password: "wrong" }, {}, undefined]) {
        assert.equal((await call(body)).err.statusCode, 403);
    }
    assert.deepEqual(calls, []);
});

test("deletes study data first and the user row last", async () => {
    const calls = setup();
    const { out, err } = await call({ password: "right" });
    assert.equal(err, undefined);
    assert.equal(out.status, 200);
    assert.deepEqual(calls, ["revoke-others", "vectors", "documents", "messages", "session",
        "profile", "student", "tokens", "devices", "user"]);
});

test("a failed vector cleanup keeps the user, so the delete can be retried", async () => {
    const calls = setup({ vectorsFail: true });
    const { err } = await call({ password: "right" });
    assert.equal(err.statusCode, 502);
    assert.deepEqual(calls, ["revoke-others"]);
});
