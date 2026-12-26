import assert from "node:assert/strict";
import { test } from "node:test";
import { takeQuestion, refundQuestion, dayKey } from "../src/services/quota.service.js";

delete process.env.UPSTASH_REDIS_REST_URL; // memory path only

test("blocks after the daily limit and allows one again after a refund", async () => {
    process.env.QUESTIONS_PER_DAY = "2";
    assert.equal((await takeQuestion("a")).allowed, true);
    assert.equal((await takeQuestion("a")).allowed, true);
    assert.equal((await takeQuestion("a")).allowed, false);
    await refundQuestion("a");
    assert.equal((await takeQuestion("a")).allowed, true);
});

test("users are counted separately", async () => {
    process.env.QUESTIONS_PER_DAY = "1";
    assert.equal((await takeQuestion("b")).allowed, true);
    assert.equal((await takeQuestion("c")).allowed, true);
});

test("the day rolls over at midnight IST", () => {
    assert.notEqual(dayKey(Date.parse("2026-12-25T18:29:00Z")), dayKey(Date.parse("2026-12-25T18:31:00Z")));
});
