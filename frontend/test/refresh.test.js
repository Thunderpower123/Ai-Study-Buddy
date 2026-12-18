import assert from "node:assert/strict";
import { test } from "node:test";
import axios from "axios";
import { attachRefreshInterceptor } from "../src/utils/refreshInterceptor.js";

// F26: an expired access token is refreshed once, transparently; a failed refresh logs out cleanly.

function respond(config, status, data = {}) {
    const response = { status, data, config, headers: {}, statusText: "" };
    if (status < 400) return Promise.resolve(response);
    return Promise.reject(new axios.AxiosError(`status ${status}`, "ERR_BAD_REQUEST", config, null, response));
}

// A fake server behind a real axios instance: /sessions needs a fresh token, /users/refresh gives one.
function makeApi({ refreshWorks = true, sessionsAlways401 = false, failWith500 = false } = {}) {
    const calls = [];
    let fresh = false;
    const api = axios.create({
        baseURL: "/api",
        adapter: async (config) => {
            calls.push(config.url);
            if (config.url.includes("/users/refresh")) {
                if (!refreshWorks) return respond(config, 401);
                fresh = true;
                return respond(config, 200);
            }
            if (config.url.includes("/users/login")) return respond(config, 401, { message: "Wrong password" });
            if (failWith500) return respond(config, 500);
            return respond(config, fresh && !sessionsAlways401 ? 200 : 401, { ok: fresh });
        },
    });
    let authFailures = 0;
    attachRefreshInterceptor(api, { onAuthFailure: () => authFailures++ });
    return { api, calls, failures: () => authFailures };
}

test("a 401 triggers one refresh, then the original request is retried and succeeds", async () => {
    const { api, calls, failures } = makeApi();
    const res = await api.get("/sessions");
    assert.equal(res.status, 200);
    assert.deepEqual(calls, ["/sessions", "/users/refresh", "/sessions"]);
    assert.equal(failures(), 0);
});

test("concurrent 401s share a single refresh call", async () => {
    const { api, calls } = makeApi();
    const results = await Promise.all([api.get("/sessions"), api.get("/sessions"), api.get("/sessions")]);
    assert.ok(results.every((r) => r.status === 200));
    assert.equal(calls.filter((u) => u.includes("/users/refresh")).length, 1);
});

test("a failed refresh rejects the original 401, logs out once, and does not loop", async () => {
    const { api, calls, failures } = makeApi({ refreshWorks: false });
    await assert.rejects(api.get("/sessions"), (e) => e.response.status === 401);
    assert.deepEqual(calls, ["/sessions", "/users/refresh"]);
    assert.equal(failures(), 1);
});

test("a retry that is still 401 is not retried again", async () => {
    const { api, calls } = makeApi({ sessionsAlways401: true });
    await assert.rejects(api.get("/sessions"), (e) => e.response.status === 401);
    assert.deepEqual(calls, ["/sessions", "/users/refresh", "/sessions"]);
});

test("a wrong-password login 401 does not trigger a refresh", async () => {
    const { api, calls } = makeApi();
    await assert.rejects(api.post("/users/login", {}), (e) => e.response.status === 401);
    assert.deepEqual(calls, ["/users/login"]);
});

test("non-401 errors pass through untouched", async () => {
    const { api, calls } = makeApi({ failWith500: true });
    await assert.rejects(api.get("/sessions"), (e) => e.response.status === 500);
    assert.deepEqual(calls, ["/sessions"]);
});
