import assert from "node:assert/strict";
import { test } from "node:test";
import { assertEnv, REQUIRED_ENV } from "../src/config/env.js";

const full = Object.fromEntries(REQUIRED_ENV.map((key) => [key, key === "OWNER_TOKEN_SECRET" ? "x".repeat(32) : "x"]));

test("passes when every required setting is present", () => {
    assert.doesNotThrow(() => assertEnv(full));
});

test("names each missing or blank setting", () => {
    for (const key of REQUIRED_ENV) {
        for (const value of [undefined, "", "   "]) {
            assert.throws(() => assertEnv({ ...full, [key]: value }), new RegExp(`settings: ${key}\\.`));
        }
    }
});

test("rejects a short owner token secret without printing it", () => {
    const secret = "too-short";
    assert.throws(() => assertEnv({ ...full, OWNER_TOKEN_SECRET: secret }),
        (error) => error.message.includes("OWNER_TOKEN_SECRET") && !error.message.includes(secret));
});
