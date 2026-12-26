import assert from "node:assert/strict";
import { test } from "node:test";
import { once } from "node:events";
import { app } from "../src/app.js";

test("C15: headers cover health, 404, malformed JSON and CORS preflight", async () => {
    const previous = process.env.NODE_ENV;
    process.env.NODE_ENV = "production";
    const server = app.listen(0, "127.0.0.1");
    try {
        await once(server, "listening");
        const base = `http://127.0.0.1:${server.address().port}`;
        for (const [path, options, status] of [
            ["/health", {}, 200],
            ["/missing", {}, 404],
            ["/api/users/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{" }, 400],
        ]) {
            const response = await fetch(base + path, options);
            assert.equal(response.status, status);
            assert.equal(response.headers.get("x-powered-by"), null);
            assert.equal(response.headers.get("x-content-type-options"), "nosniff");
            assert.equal(response.headers.get("x-frame-options"), "DENY");
            assert.equal(response.headers.get("strict-transport-security"), "max-age=31536000");
            assert.ok(response.headers.get("content-security-policy").includes("default-src 'none'"));
        }
        const response = await fetch(base + "/health", {
            method: "OPTIONS",
            headers: { Origin: "http://localhost:5173", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-service-key,authorization" },
        });
        assert.equal(response.status, 204);
        const allowed = response.headers.get("access-control-allow-headers").toLowerCase();
        assert.ok(allowed.includes("authorization"));
        assert.ok(!allowed.includes("x-service-key"));
        assert.equal(response.headers.get("access-control-expose-headers"), "X-Request-Id");
    } finally {
        if (previous === undefined) delete process.env.NODE_ENV;
        else process.env.NODE_ENV = previous;
        await new Promise(resolve => server.close(resolve));
    }
});
