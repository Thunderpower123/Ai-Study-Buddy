import assert from "node:assert/strict";
import { test } from "node:test";
import { assertEnv, REQUIRED_ENV } from "../src/config/env.js";

const full = Object.fromEntries(REQUIRED_ENV.map((key) => [key, "x"]));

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
