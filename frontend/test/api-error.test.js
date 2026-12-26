import { test } from "node:test";
import assert from "node:assert/strict";
import { apiErrorMessage } from "../src/utils/apiError.js";
for (const status of [400, 413, 422, 429, 504]) {
  test(`API ${status} displays its message`, () => assert.equal(apiErrorMessage({ response: { status, data: { message: "Limit reached" } } }), "Limit reached"));
}
test("unexpected errors use a safe message", () => assert.equal(apiErrorMessage({ response: { status: 500, data: { message: "secret" } } }, "Try again"), "Try again"));
