import assert from "node:assert/strict";
import { test, mock, afterEach, beforeEach } from "node:test";
import bcrypt from "bcrypt";
import { OAuth2Client } from "google-auth-library";
import { User } from "../src/models/user.models.js";
import { AuthSession } from "../src/models/auth-session.models.js";
import * as auth from "../src/controllers/auth.controller.js";
import { startSession } from "../src/services/auth-session.service.js";
import { verifyJWT } from "../src/middleware/auth.middleware.js";

Object.assign(process.env, {
    ACCESS_TOKEN_SECRET: "test-access", ACCESS_TOKEN_EXPIRY: "15m",
    REFRESH_TOKEN_SECRET: "test-refresh", REFRESH_TOKEN_EXPIRY: "7d",
});

let rows, users;
const same = (a, b) => String(a) === String(b);
const matches = (row, filter) => Object.entries(filter).every(([key, want]) => {
    const got = row[key];
    if (want === null) return got == null;
    if (want?.$gt !== undefined) return got > want.$gt;
    if (want?.$ne !== undefined) return !same(got, want.$ne);
    return same(got, want);
});
const query = (value) => ({ select: async () => value, then: (ok, bad) => Promise.resolve(value).then(ok, bad) });

beforeEach(() => {
    rows = []; users = [];
    mock.method(AuthSession, "create", async (doc) => { rows.push({ revokedAt: null, ...doc }); return doc; });
    mock.method(AuthSession, "findOne", async (f) => rows.find((r) => matches(r, f)) ?? null);
    mock.method(AuthSession, "exists", async (f) => (rows.some((r) => matches(r, f)) ? {} : null));
    mock.method(AuthSession, "findOneAndUpdate", async (f, set) => {
        const row = rows.find((r) => matches(r, f));
        if (row) Object.assign(row, set);
        return row ?? null;
    });
    mock.method(AuthSession, "updateMany", async (f, set) => { rows.filter((r) => matches(r, f)).forEach((r) => Object.assign(r, set)); });
    mock.method(User, "findById", (id) => query(users.find((u) => same(u._id, id)) ?? null));
    mock.method(User, "findOne", (f) => query(users.find((u) =>
        (f.email && u.email === f.email) || (f.googleId && u.googleId === f.googleId)
        || f.$or?.some((c) => (c.email && u.email === c.email) || (c.googleId && u.googleId === c.googleId))) ?? null));
});
afterEach(() => mock.restoreAll());

async function addUser(extra = {}) {
    const u = new User({ name: "A", email: "a@x.test", emailVerified: true, password: await bcrypt.hash("password1", 4), ...extra });
    u.save = async () => u;
    users.push(u);
    return u;
}

async function run(handler, req) {
    const out = { status: 200, cookies: {}, options: {} };
    await new Promise((resolve) => {
        const res = {
            status(c) { out.status = c; return this; },
            cookie(n, v, o) { out.cookies[n] = v; out.options[n] = o; return this; },
            clearCookie() { return this; },
            json(b) { out.body = b; resolve(); return this; },
        };
        handler({ body: {}, cookies: {}, headers: {}, header: () => undefined, ...req }, res, (e) => { out.err = e; out.passed = true; resolve(); });
    });
    return out;
}

const login = () => run(auth.loginUser, { body: { email: "a@x.test", password: "password1" } });
const refresh = (token) => run(auth.refreshAccessToken, { cookies: { refreshToken: token } });
const guard = async (token) => {
    const req = { method: "GET", cookies: { accessToken: token }, header: () => undefined };
    const out = { status: 200 };
    await new Promise((resolve) => {
        verifyJWT(req, { status(c) { out.status = c; return this; }, json() { resolve(); } }, () => resolve());
    });
    return { ...out, req };
};
const google = (email = "a@x.test") => {
    mock.method(OAuth2Client.prototype, "verifyIdToken", async () => ({
        getPayload: () => ({ sub: "g-1", email, name: "A", email_verified: true }),
    }));
    return run(auth.googleLogin, { body: { idToken: "t" } });
};
const later = () => rows.forEach((r) => { if (r.rotatedAt) r.rotatedAt = new Date(Date.now() - 60_000); });

test("F6: two devices stay signed in and both can refresh", async () => {
    await addUser();
    const phone = await login();
    const laptop = await login();
    assert.equal((await refresh(phone.cookies.refreshToken)).status, 200);
    assert.equal((await refresh(laptop.cookies.refreshToken)).status, 200);
});

test("only a hash of the refresh token is stored", async () => {
    await addUser();
    const { cookies } = await login();
    assert.ok(!JSON.stringify(rows).includes(cookies.refreshToken));
});

test("rotation: reusing an old refresh token revokes that device only", async () => {
    await addUser();
    const phone = await login();
    const laptop = await login();
    const next = await refresh(phone.cookies.refreshToken);
    assert.notEqual(next.cookies.refreshToken, phone.cookies.refreshToken);
    later();
    assert.equal((await refresh(phone.cookies.refreshToken)).status, 401);
    assert.equal((await refresh(next.cookies.refreshToken)).status, 401);
    assert.equal((await guard(next.cookies.accessToken)).status, 401);
    assert.equal((await refresh(laptop.cookies.refreshToken)).status, 200);
});

test("two tabs refreshing together do not revoke the device", async () => {
    await addUser();
    const { cookies } = await login();
    const first = await refresh(cookies.refreshToken);
    const second = await refresh(cookies.refreshToken);
    assert.equal(second.status, 200);
    assert.equal(second.cookies.refreshToken, undefined);
    assert.equal((await refresh(first.cookies.refreshToken)).status, 200);
});

test("logout ends that device's access token at once", async () => {
    await addUser();
    const phone = await login();
    const laptop = await login();
    const { req } = await guard(phone.cookies.accessToken);
    await run(auth.logoutUser, req);
    assert.equal((await guard(phone.cookies.accessToken)).status, 401);
    assert.equal((await guard(laptop.cookies.accessToken)).status, 200);
});

test("changing the password signs out the other devices", async () => {
    await addUser();
    const phone = await login();
    const laptop = await login();
    const { req } = await guard(phone.cookies.accessToken);
    await run(auth.changePassword, { ...req, body: { currentPassword: "password1", newPassword: "password2" } });
    assert.equal((await guard(phone.cookies.accessToken)).status, 200);
    assert.equal((await guard(laptop.cookies.accessToken)).status, 401);
});

test("F5: a verified password account keeps password login after Google links", async () => {
    await addUser();
    assert.equal((await google()).status, 200);
    assert.equal((await login()).status, 200);
});

test("F5: an account already flipped to Google can use its password again", async () => {
    await addUser({ provider: "google", googleId: "g-1", emailVerified: false });
    assert.equal((await google()).status, 200);
    assert.equal((await login()).status, 200);
});

test("F5: linking Google to an unverified account drops its password and sessions", async () => {
    const user = await addUser({ emailVerified: false });
    const squatter = { cookies: await startSession(user) };
    assert.equal((await google()).status, 200);
    assert.equal(user.password, undefined);
    assert.equal(user.emailVerified, true);
    assert.equal((await guard(squatter.cookies.accessToken)).status, 401);
    assert.notEqual((await login()).status, 200);
});

test("F10: cookie flags come from the environment and cookies expire", async () => {
    await addUser();
    process.env.COOKIE_SAMESITE = "strict";
    process.env.COOKIE_SECURE = "true";
    try {
        const { options } = await login();
        assert.equal(options.refreshToken.sameSite, "strict");
        assert.equal(options.refreshToken.secure, true);
        assert.ok(options.refreshToken.maxAge > 6 * 86_400_000);
        assert.ok(options.accessToken.maxAge <= 15 * 60_000);
    } finally {
        delete process.env.COOKIE_SAMESITE;
        delete process.env.COOKIE_SECURE;
    }
});
