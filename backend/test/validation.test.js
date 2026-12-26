import { test } from "node:test";
import assert from "node:assert/strict";
import { validateApiRequest } from "../src/middleware/validate.js";
const id = "a".repeat(24);
function validate(method, path, body, query = {}) {
    let error;
    validateApiRequest({ method, path, body, query }, {}, err => { error = err; });
    return error;
}
for (const [method, path, body, query] of [
    ["POST", "/users/login", { email: { $ne: null }, password: "password123" }],
    ["POST", "/USERS/LOGIN", { email: { $ne: null }, password: "password123" }],
    ["POST", "/users/login", JSON.parse('{"email":"a@b.test","password":"password123","__proto__":{}}')],
    ["POST", "/users/login", { email: "a@b.test", password: "password123", constructor: "bad" }],
    ["POST", "/users/register", { name: "A", email: "a@b.test", password: "123" }],
    ["POST", "/users/google", { idToken: [] }],
    ["POST", "/users/verify-email", {}], ["POST", "/users/reset-password", { token: "t", password: 123 }],
    ["POST", "/users/forgot-password", { email: false }], ["POST", "/users/resend-verification", { email: false }],
    ["POST", "/users/refresh", { refreshToken: {} }], ["POST", "/users/logout", { unexpected: true }],
    ["GET", "/users/me", {}, { secret: "x" }], ["DELETE", "/users/account", {}],
    ["PUT", "/users/change-password", { currentPassword: "p", newPassword: [] }],
    ["PUT", "/profile", { interests: "bad" }], ["GET", "/profile", {}, { x: "y" }],
    ["POST", "/student-details", { education: "other" }], ["GET", "/student-details", {}, { x: "y" }],
    ["GET", "/sessions", {}, { x: "y" }], ["POST", "/sessions", []],
    ["GET", "/sessions/not-id"], ["DELETE", "/sessions/not-id"],
    ["GET", "/documents/upload-limits", {}, { x: "y" }],
    ["GET", "/sessions/no/documents"], ["POST", `/sessions/${id}/documents/presign`, { filename: {} }],
    ["POST", "/documents/no/complete"], ["DELETE", "/documents/no"],
    ["GET", `/documents/${id}/original`, {}, { page: "-1" }],
    ["POST", `/chat/${id}`, { content: "x".repeat(8001) }],
    ["POST", `/chat/${id}`, { content: "hello", mode: "invalid" }],
    ["GET", `/chat/${id}`, {}, { before: "no" }],
]) {
    test(`C29 rejects ${method} ${path} invalid input`, () => assert.equal(validate(method, path, body, query)?.statusCode, 400));
}
test("C29 accepts frontend profile form and valid chat scope", () => {
    assert.equal(validate("PUT", "/profile", { education: "", year: "", yearOfPassing: "", interests: [] }), undefined);
    assert.equal(validate("POST", `/chat/${id}`, { content: "Explain this", mode: "extended", documentIds: [id], chapter: "3" }), undefined);
});
