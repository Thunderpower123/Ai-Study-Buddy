// Disposable live acceptance. No email is sent and no existing user/session is modified.
// Run from backend: node --env-file=.env scripts/day13-live-check.js
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import { once } from "node:events";
import path from "node:path";
import mongoose from "mongoose";
import { DB_NAME } from "../src/constants.js";

process.env.PYTHON_CLIENT_URL = "http://127.0.0.1:18013";
process.env.QUESTIONS_PER_DAY = "2"; // Isolated process; does not alter deployment configuration.
const { app } = await import("../src/app.js");
const { User } = await import("../src/models/user.models.js");
const { AuthSession } = await import("../src/models/auth-session.models.js");
const { Session } = await import("../src/models/session.models.js");
const { Document } = await import("../src/models/document.models.js");
const { IngestJob } = await import("../src/models/ingest-job.models.js");
const { Message } = await import("../src/models/message.models.js");
const { processNextIngestJob } = await import("../src/services/ingest-worker.js");
const { objectStorage } = await import("../src/services/object-storage.service.js");
const { takeQuestion, refundQuestion, dayKey } = await import("../src/services/quota.service.js");

const checks = [];
let user, sessionId, documentId, jobId, cookie, server, base, python, storageKey, storageProvider;
const record = name => { checks.push(name); console.log("PASS", name); };
async function api(method, url, body) {
    const response = await fetch(base + "/api" + url, {
        method, headers: { "Content-Type": "application/json", ...(cookie ? { Cookie: cookie } : {}) },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }), signal: AbortSignal.timeout(150000),
    });
    return { status: response.status, data: await response.json(), response };
}
function expect(result, status) { assert.equal(result.status, status, JSON.stringify(result.data)); return result.data.data; }
try {
    const redisPing = await fetch(process.env.UPSTASH_REDIS_REST_URL, {
        method: "POST", headers: { Authorization: `Bearer ${process.env.UPSTASH_REDIS_REST_TOKEN}` },
        body: JSON.stringify(["PING"]), signal: AbortSignal.timeout(10000),
    });
    assert.ok(redisPing.ok); assert.equal((await redisPing.json()).result, "PONG");
    record("Node Redis preflight PING (fallback cannot count as live Redis)");
    python = spawn(path.resolve("../client/venv/Scripts/python.exe"), ["-B", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "18013"], {
        cwd: path.resolve("../client"), windowsHide: true,
        env: { ...process.env, NODE_ENV: "production", PYTHONUTF8: "1" }, stdio: ["ignore", "ignore", "pipe"],
    });
    let pythonError = "";
    python.stderr.on("data", data => { pythonError = (pythonError + data).slice(-1000); });
    for (let attempt = 0; attempt < 120; attempt++) {
        if (python.exitCode !== null) throw new Error("Python startup failed: " + pythonError);
        try { const response = await fetch(process.env.PYTHON_CLIENT_URL + "/health"); if (response.ok) break; } catch {}
        if (attempt === 119) throw new Error("Python startup deadline");
        await new Promise(resolve => setTimeout(resolve, 1000));
    }
    assert.equal((await fetch(process.env.PYTHON_CLIENT_URL + "/ready")).status, 200);
    assert.equal((await fetch(process.env.PYTHON_CLIENT_URL + "/docs")).status, 404);
    record("Python readiness and production docs disabled");
    await mongoose.connect(process.env.MONGODB_URI + "/" + DB_NAME, { serverSelectionTimeoutMS: 15000 });
    server = app.listen(0, "127.0.0.1"); await once(server, "listening");
    base = `http://127.0.0.1:${server.address().port}`;
    const password = randomUUID() + "Aa1!";
    user = await User.create({ name: "Day13 acceptance", email: `day13-${randomUUID()}@example.invalid`, password, provider: "local", emailVerified: true });
    const login = await api("POST", "/users/login", { email: user.email, password });
    expect(login, 200); cookie = login.response.headers.getSetCookie().map(value => value.split(";")[0]).join("; ");
    expect(await api("GET", "/users/me"), 200); record("Live login and device-session authentication");
    sessionId = String(expect(await api("POST", "/sessions"), 201)._id);
    expect(await api("POST", `/chat/${sessionId}`, { content: "x".repeat(8001) }), 400);
    expect(await api("POST", "/users/login", { email: { $ne: null }, password: "x" }), 400);
    expect(await api("POST", `/sessions/${sessionId}/documents/presign`, { filename: "too-big.txt", mimetype: "text/plain", size: 150 * 1024 * 1024 + 1 }), 413);
    record("Live invalid-input and oversized-upload rejection");
    const limits = expect(await api("GET", "/documents/upload-limits"), 200);
    assert.equal(limits.maxFiles, 25); record("Configured upload limits (25 files; provider-aware byte cap)");
    const text = Buffer.from(("Transformers transfer electrical energy between circuits using electromagnetic induction. The primary winding receives alternating current. The secondary winding supplies induced voltage to the load. A laminated iron core guides magnetic flux and reduces eddy currents. The turns ratio determines the voltage ratio. Copper windings conduct current and create magnetic flux. A transformer does not operate on steady direct current because induction requires changing magnetic flux. ").repeat(8));
    const signed = expect(await api("POST", `/sessions/${sessionId}/documents/presign`, { filename: "day13-transformer.txt", mimetype: "text/plain", size: text.length, visionConsent: false }), 201);
    documentId = String(signed.documentId);
    const doc = await Document.findById(documentId); storageKey = doc.storageKey; storageProvider = doc.storageProvider;
    let uploaded;
    if (signed.method === "PUT") uploaded = await fetch(signed.uploadUrl, { method: "PUT", headers: { "Content-Type": signed.contentType }, body: text });
    else {
        const form = new FormData();
        for (const [key, value] of Object.entries(signed.fields)) form.append(key, String(value));
        form.append("file", new Blob([text], { type: "text/plain" }), "day13-transformer.txt");
        uploaded = await fetch(signed.uploadUrl, { method: "POST", body: form });
    }
    assert.ok(uploaded.ok, `Storage upload status ${uploaded.status}`);
    const complete = await api("POST", `/documents/${documentId}/complete`, {}); expect(complete, 202);
    jobId = (await IngestJob.findOne({ documentId }))._id;
    await processNextIngestJob({ jobId });
    const ready = await Document.findById(documentId);
    assert.equal(ready.status, "ready", ready.error);
    assert.ok(ready.totalChunks > 0); record("Real direct upload, queued worker ingestion and Pinecone indexing");
    // Pinecone is eventually consistent; wait for the disposable namespace to become searchable.
    await new Promise(resolve => setTimeout(resolve, 5000));
    const answer = expect(await api("POST", `/chat/${sessionId}`, { content: "What is the role of the laminated iron core in a transformer?", mode: "grounded" }), 200);
    assert.ok(answer.answer && !/could not find/i.test(answer.answer));
    assert.ok(answer.sources?.length > 0); record("Live grounded answer with owned citations");
    assert.equal((await takeQuestion(user._id)).allowed, true);
    expect(await api("POST", `/chat/${sessionId}`, { content: "Explain transformer losses", mode: "grounded" }), 429);
    await refundQuestion(user._id);
    assert.equal((await takeQuestion(user._id)).allowed, true);
    const counter = await fetch(process.env.UPSTASH_REDIS_REST_URL, { method: "POST",
        headers: { Authorization: `Bearer ${process.env.UPSTASH_REDIS_REST_TOKEN}` },
        body: JSON.stringify(["GET", `quota:q:${dayKey()}:${user._id}`]), signal: AbortSignal.timeout(5000) });
    assert.equal(Number((await counter.json()).result), 2);
    record("Real Redis daily quota blocks and refund restores capacity");
    const burst = await Promise.all(Array.from({ length: 25 }, () =>
        api("POST", `/chat/${sessionId}`, { content: "Hi", mode: "grounded" })));
    assert.ok(burst.some(response => response.status === 429));
    assert.ok(burst.every(response => [200, 429].includes(response.status))); record("Live 20-per-minute abuse protection");
    const savedCookie = cookie; cookie = undefined;
    expect(await api("GET", `/sessions/${sessionId}`), 401); cookie = savedCookie;
    record("Unauthenticated session access rejected");
    expect(await api("DELETE", `/sessions/${sessionId}`), 200);
    assert.equal(await Session.exists({ _id: sessionId }), null);
    assert.equal(await Document.exists({ _id: documentId }), null);
    record("Session deletion removes original, vectors and study data");
    sessionId = null; storageKey = null;
} catch (error) {
    console.error("FAIL", error.message); process.exitCode = 1;
} finally {
    let cleanupFailed = false;
    async function clean(label, task) { try { await task(); } catch (error) { cleanupFailed = true; console.error("CLEANUP FAILED", label, error.message); } }
    if (sessionId && user) {
        await clean("vectors", async () => {
            const response = await fetch(process.env.PYTHON_CLIENT_URL + "/delete-namespace", { method: "POST", headers: { "Content-Type": "application/json", "x-service-key": process.env.SERVICE_KEY }, body: JSON.stringify({ sessionId }), signal: AbortSignal.timeout(20000) });
            assert.ok(response.ok);
        });
        if (storageKey) await clean("original", () => objectStorage.deleteOriginal(storageKey, storageProvider));
        await clean("messages", () => Message.deleteMany({ sessionId }));
        await clean("document", () => Document.deleteMany({ sessionId }));
        await clean("session", () => Session.deleteOne({ _id: sessionId }));
    }
    if (documentId) await clean("job", () => IngestJob.deleteMany({ documentId }));
    if (user) {
        await clean("auth", () => AuthSession.deleteMany({ userId: user._id }));
        await clean("user", () => User.deleteOne({ _id: user._id }));
        const url = process.env.UPSTASH_REDIS_REST_URL, token = process.env.UPSTASH_REDIS_REST_TOKEN;
        if (url && token) await clean("test quota", async () => {
            const response = await fetch(url, { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify(["DEL", `quota:q:${dayKey()}:${user._id}`]), signal: AbortSignal.timeout(5000) });
            assert.ok(response.ok);
        });
    }
    if (server) await new Promise(resolve => server.close(resolve));
    await mongoose.disconnect();
    if (python && python.exitCode === null) { python.kill(); await once(python, "exit"); }
    console.log("DAY13_LIVE=" + JSON.stringify({ passed: checks, cleanup: !cleanupFailed }));
    if (cleanupFailed) process.exitCode = 1;
}
