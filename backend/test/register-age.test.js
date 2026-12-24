import assert from "node:assert/strict";
import { test, mock, afterEach } from "node:test";
import { User } from "../src/models/user.models.js";
import { registerUser } from "../src/controllers/auth.controller.js";

afterEach(() => mock.restoreAll());

test("signup needs no age and never stores one", async () => {
    let created;
    // findOne reports an existing email, so the request stops before any database write or mail
    mock.method(User, "findOne", async () => { created = "looked-up"; return { _id: "u1" }; });
    const out = {};
    const res = { status(c) { out.status = c; return this; }, json() { return this; } };
    await registerUser({ body: { name: "A", email: "a@x.test", password: "password123" } }, res, (e) => { throw e; });

    assert.equal(created, "looked-up"); // got past the required-field check
    assert.equal(out.status, 409);
    assert.equal(User.schema.path("age"), undefined);
});
