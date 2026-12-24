import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { rateLimit } from "../src/middleware/rate-limit.js";
import router from "../src/routes/auth.route.js";

afterEach(() => {
    mock.restoreAll();
    delete process.env.UPSTASH_REDIS_REST_URL;
    delete process.env.UPSTASH_REDIS_REST_TOKEN;
});

async function call(limiter, { ip = "1.1.1.1", body = {} } = {}) {
    const out = { status: 200, headers: {}, passed: false };
    const res = {
        set(k, v) { out.headers[k] = v; return this; },
        status(c) { out.status = c; return this; },
        json(b) { out.body = b; return this; },
    };
    await limiter({ ip, body }, res, () => { out.passed = true; });
    return out;
}

test("allows a burst up to capacity, then 429 with Retry-After, per IP", async () => {
    mock.method(Date, "now", () => 1_000_000);
    const limiter = rateLimit({ name: "t1", limit: 2, windowSec: 60 });
    assert.ok((await call(limiter)).passed);
    assert.ok((await call(limiter)).passed);
    const blocked = await call(limiter);
    assert.equal(blocked.status, 429);
    assert.equal(blocked.headers["Retry-After"], "30");
    assert.ok((await call(limiter, { ip: "2.2.2.2" })).passed);
});

test("refills one token at a time and never above capacity", async () => {
    let now = 1_000_000;
    mock.method(Date, "now", () => now);
    const limiter = rateLimit({ name: "t2", limit: 2, windowSec: 60 });
    await call(limiter);
    await call(limiter);
    now += 30_000;
    assert.ok((await call(limiter)).passed);
    assert.equal((await call(limiter)).status, 429);
    now += 600_000;
    assert.ok((await call(limiter)).passed);
    assert.ok((await call(limiter)).passed);
    assert.equal((await call(limiter)).status, 429);
});

test("an email key ignores case and spaces", async () => {
    const limiter = rateLimit({ name: "t3", limit: 1, windowSec: 60, by: "email" });
    await call(limiter, { body: { email: "a@x.test" } });
    assert.equal((await call(limiter, { ip: "9.9.9.9", body: { email: " A@X.test " } })).status, 429);
});

test("uses one atomic Redis script and never sends the raw email", async () => {
    process.env.UPSTASH_REDIS_REST_URL = "https://redis.test";
    process.env.UPSTASH_REDIS_REST_TOKEN = "t";
    let sent;
    mock.method(globalThis, "fetch", async (url, options) => {
        sent = options.body;
        return { ok: true, json: async () => ({ result: [0, 30] }) };
    });
    const out = await call(rateLimit({ name: "t4", limit: 5, windowSec: 60, by: "email" }), { body: { email: "a@x.test" } });
    assert.equal(out.status, 429);
    assert.equal(out.headers["Retry-After"], "30");
    assert.equal(JSON.parse(sent)[0], "EVAL");
    assert.ok(!sent.includes("a@x.test"));
});

test("Redis down falls back to in-memory limits instead of blocking login", async () => {
    process.env.UPSTASH_REDIS_REST_URL = "https://redis.test";
    process.env.UPSTASH_REDIS_REST_TOKEN = "t";
    mock.method(console, "warn", () => {});
    mock.method(globalThis, "fetch", async () => { throw new Error("down"); });
    const limiter = rateLimit({ name: "t5", limit: 1, windowSec: 60 });
    assert.ok((await call(limiter)).passed);
    assert.equal((await call(limiter)).status, 429);
});

test("every unauthenticated credential route is limited", () => {
    for (const path of ["/register", "/login", "/google", "/verify-email", "/resend-verification", "/forgot-password", "/reset-password"]) {
        const layer = router.stack.find((l) => l.route?.path === path);
        assert.ok(layer.route.stack.length > 1, path);
    }
});
