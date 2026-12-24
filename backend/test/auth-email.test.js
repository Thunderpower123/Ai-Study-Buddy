import assert from "node:assert/strict";
import { test, mock, afterEach, beforeEach } from "node:test";
import bcrypt from "bcrypt";
import { User } from "../src/models/user.models.js";
import { AuthSession } from "../src/models/auth-session.models.js";
import { EmailToken } from "../src/models/email-token.models.js";
import { mailer } from "../src/services/mailer.service.js";
import * as auth from "../src/controllers/auth.controller.js";

Object.assign(process.env, {
    ACCESS_TOKEN_SECRET: "test-access", ACCESS_TOKEN_EXPIRY: "15m",
    REFRESH_TOKEN_SECRET: "test-refresh", REFRESH_TOKEN_EXPIRY: "7d",
    APP_URL: "http://app.test",
});

let users, tokens, mails, revoked;
const query = (value) => ({ select: async () => value, then: (ok, bad) => Promise.resolve(value).then(ok, bad) });

function makeUser(doc) {
    const u = new User(doc);
    u.save = async () => u;
    users.push(u);
    return u;
}

beforeEach(() => {
    users = []; tokens = []; mails = []; revoked = [];
    mock.method(mailer, "send", async (mail) => { mails.push(mail); });
    mock.method(AuthSession, "create", async (d) => d);
    mock.method(AuthSession, "updateMany", async (filter) => { revoked.push(filter); });
    mock.method(User, "create", async (doc) => makeUser({ ...doc, password: await bcrypt.hash(doc.password, 4) })); // the real save hook hashes
    mock.method(User, "findOne", (f) => query(users.find((u) => u.email === f.email) ?? null));
    mock.method(User, "findById", (id) => query(users.find((u) => String(u._id) === String(id)) ?? null));
    mock.method(EmailToken, "deleteMany", async (f) => {
        tokens = tokens.filter((t) => !(String(t.userId) === String(f.userId) && t.purpose === f.purpose));
    });
    mock.method(EmailToken, "create", async (d) => { tokens.push(d); return d; });
    mock.method(EmailToken, "findOneAndDelete", async (f) => {
        const i = tokens.findIndex((t) => t.tokenHash === f.tokenHash && t.purpose === f.purpose && t.expiresAt > f.expiresAt.$gt);
        return i < 0 ? null : tokens.splice(i, 1)[0];
    });
});
afterEach(() => mock.restoreAll());

async function run(handler, body) {
    const out = { status: 200, cookies: {} };
    await new Promise((resolve) => {
        const res = {
            status(c) { out.status = c; return this; },
            cookie(n, v) { out.cookies[n] = v; return this; },
            json(b) { out.body = b; resolve(); return this; },
        };
        handler({ body, headers: {} }, res, (e) => { out.err = e; out.status = 500; resolve(); });
    });
    await new Promise((r) => setTimeout(r, 20)); // mail is sent after the response
    return out;
}

const signup = () => run(auth.registerUser, { name: "A", email: "a@x.test", age: 20, password: "password1" });
const login = (password = "password1") => run(auth.loginUser, { email: "a@x.test", password });
const linkToken = () => mails.at(-1).text.match(/#token=([a-f0-9]+)/)[1];
const existing = async (extra) => makeUser({ name: "A", email: "a@x.test", password: await bcrypt.hash("password1", 4), ...extra });

test("signup emails a link and login is blocked until it is used", async () => {
    await signup();
    assert.equal(mails.length, 1);
    assert.match(mails[0].text, /http:\/\/app\.test\/verify-email#token=/);
    const blocked = await login();
    assert.equal(blocked.status, 403);
    assert.equal(blocked.body.code, "EMAIL_NOT_VERIFIED");
    assert.deepEqual(blocked.cookies, {});
    assert.equal((await run(auth.verifyEmail, { token: linkToken() })).status, 200);
    assert.equal((await login()).status, 200);
});

test("only the token hash is stored, and a link works once", async () => {
    await signup();
    const token = linkToken();
    assert.ok(!JSON.stringify(tokens).includes(token));
    await run(auth.verifyEmail, { token });
    assert.equal((await run(auth.verifyEmail, { token })).status, 400);
});

test("an expired link is refused", async () => {
    await signup();
    tokens[0].expiresAt = new Date(Date.now() - 1);
    assert.equal((await run(auth.verifyEmail, { token: linkToken() })).status, 400);
});

test("resend replaces the old link", async () => {
    await signup();
    const first = linkToken();
    await run(auth.resendVerification, { email: "a@x.test" });
    assert.equal((await run(auth.verifyEmail, { token: first })).status, 400);
    assert.equal((await run(auth.verifyEmail, { token: linkToken() })).status, 200);
});

test("forgot and resend answer the same for unknown addresses", async () => {
    await existing({ emailVerified: true });
    for (const handler of [auth.forgotPassword, auth.resendVerification]) {
        const known = await run(handler, { email: "a@x.test" });
        const unknown = await run(handler, { email: "nobody@x.test" });
        assert.deepEqual([unknown.status, unknown.body], [known.status, known.body]);
    }
    assert.ok(mails.every((m) => m.to === "a@x.test"));
});

test("reset sets the password, proves the email and ends every session", async () => {
    const user = await existing();
    await run(auth.forgotPassword, { email: "A@X.test " });
    const token = linkToken();
    assert.equal((await run(auth.resetPassword, { token, password: "short" })).status, 400);
    assert.equal((await run(auth.resetPassword, { token, password: "newpassword" })).status, 200);
    assert.equal(user.password, "newpassword"); // hashed by the save hook, stubbed here
    assert.equal(user.emailVerified, true);
    assert.equal(revoked.length, 1);
});

test("a verify link cannot reset a password", async () => {
    await signup();
    assert.equal((await run(auth.resetPassword, { token: linkToken(), password: "newpassword" })).status, 400);
});

test("a mail failure does not fail signup", async () => {
    mock.method(console, "error", () => {});
    mock.method(mailer, "send", async () => { throw new Error("down"); });
    assert.equal((await signup()).status, 201);
});
