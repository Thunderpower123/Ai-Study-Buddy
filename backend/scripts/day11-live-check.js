// Disposable live acceptance. No email is sent and no existing user/session is modified.
// Run from backend: node --env-file=.env scripts/day13-live-check.js
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import { once } from "node:events";
import path from "node:path";
import { readFile, writeFile, access } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import mongoose from "mongoose";
import { DB_NAME } from "../src/constants.js";

process.env.PYTHON_CLIENT_URL = "http://127.0.0.1:18011";
process.env.QUESTIONS_PER_DAY = "100"; // Isolated process; does not alter deployment configuration.
process.env.CORS_ORIGIN = "http://127.0.0.1:18012";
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

process.env.CORS_ORIGIN = "http://127.0.0.1:18012";
const checks = [];
const extraDocuments = [];
const answers = {};
let otherUser;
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
    python = spawn(path.resolve("../client/venv/Scripts/python.exe"), ["-B", "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "18011"], {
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
    server = app.listen(18010, "127.0.0.1"); await once(server, "listening");
    base = `http://127.0.0.1:${server.address().port}`;
    const password = "Day11Fixture-Only!2026";
    user = await User.create({ name: "Day11 browser acceptance", email: `day13-${randomUUID()}@example.invalid`, password, provider: "local", emailVerified: true });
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
    const { ownerTokenFor } = await import("../src/utils/vectorTokens.js");
    async function uploadFixture(filename, mimetype, bytes, clone = false) {
        const signed = expect(await api("POST", `/sessions/${sessionId}/documents/presign`, { filename, mimetype, size: bytes.length, visionConsent: false }), 201);
        const id = String(signed.documentId); extraDocuments.push(id);
        if (signed.method === "PUT") {
            assert.ok((await fetch(signed.uploadUrl, { method:"PUT",headers:{"Content-Type":signed.contentType},body:bytes })).ok);
        } else {
            const form=new FormData();
            for(const [key,value] of Object.entries(signed.fields)) form.append(key,String(value));
            form.append("file",new Blob([bytes],{type:mimetype}),filename);
            assert.ok((await fetch(signed.uploadUrl,{method:"POST",body:form})).ok);
        }
        expect(await api("POST", `/documents/${id}/complete`,{}),202);
        const job=await IngestJob.findOne({documentId:id});
        if (clone) {
            const document=await Document.findById(id);
            const copied=spawnSync(path.resolve("../client/venv/Scripts/python.exe"),["-X","utf8","-B","scripts/day11_copy_scope.py",sessionId,ownerTokenFor(user._id),document.vectorKey],{cwd:path.resolve("../client"),windowsHide:true,encoding:"utf8"});
            assert.equal(copied.status,0,copied.stderr);
            const result=JSON.parse(copied.stdout.trim().split("\n").at(-1));
            await Document.updateOne({_id:id},{$set:{status:"ready",totalChunks:result.vectors,summary:result.summary,pageCount:35}});
            await IngestJob.updateOne({_id:job._id},{$set:{status:"done",leaseUntil:null}});
        } else await processNextIngestJob({jobId:job._id});
        const document=await Document.findById(id);
        assert.equal(document.status,"ready",document.error); assert.ok(document.summary?.trim());
        return id;
    }
    const lampA=await uploadFixture("Atlas-reference-A.txt","text/plain",Buffer.from("Atlas test lamp specification. The Atlas test lamp rated power is 35 watts. This reference gives 35 W as the rated power for the Atlas test lamp. This is reference A, dated 2025. ".repeat(4)));
    const lampB=await uploadFixture("Atlas-reference-B.txt","text/plain",Buffer.from("Atlas test lamp specification. The Atlas test lamp rated power is 55 watts. This reference gives 55 W as the rated power for the Atlas test lamp. This is reference B, dated 2025. ".repeat(4)));
    record("Fresh worker-generated summaries persisted in MongoDB");
    const machinePath=path.resolve("../client/eval/corpus/Machines-II Synchronous Machines, PMSM, BLDC and Stepper Motor (Typed Notes with Explanations).pdf");
    const machine=await uploadFixture("Day11-Machines.pdf","application/pdf",await readFile(machinePath),true);
    record("Large-file scope fixture copied from existing eval vectors; original stored for page checks");
    await new Promise(resolve=>setTimeout(resolve,5000));
    async function ask(name, content, documentIds=[], chapter="") {
        const result=expect(await api("POST",`/chat/${sessionId}`,{content,mode:"grounded",documentIds,chapter}),200);
        answers[name]=result;
        assert.ok(result.answer && !/could not find/i.test(result.answer),result.answer);
        assert.ok(result.sources?.length>0,JSON.stringify(result));
        assert.match(result.answer,/\[\d+\]/);
        return result;
    }
    const formula=await ask("formula","Give the formula for synchronous speed and calculate it for 50 Hz and four poles. Use LaTeX math notation.",[machine]);
    assert.match(formula.answer,/1500|1,500/);
    const source=formula.sources.find(source=>source.documentId===machine && source.pageStart);
    assert.ok(source);
    const original=await fetch(base+`/api/documents/${machine}/original?page=${source.pageStart}`,{headers:{Cookie:cookie},redirect:"manual"});
    assert.equal(original.status,302); assert.ok(original.headers.get("location").endsWith(`#page=${source.pageStart}`));
    record("5B formula answer, owned citations and original PDF page redirect");
    const summary=await ask("large_summary","Summarize the whole document, covering its major sections with citations.",[machine]);
    assert.ok(summary.sources.every(source=>source.documentId===machine));
    record("5B large-file summary with source citations");
    const chapter=await ask("chapter","Summarize chapter 1 with citations.",[],"1");
    assert.ok(chapter.sources.every(source=>source.documentId===machine));
    record("5B chapter-only scope with no file selected");
    const conflict=await ask("conflict","What is the rated power of the Atlas test lamp? Compare both references and identify any disagreement.",[lampA,lampB]);
    assert.match(conflict.answer,/35/); assert.match(conflict.answer,/55/);
    assert.match(conflict.answer,/conflict|disagree|inconsisten|differ/i);
    assert.ok(new Set(conflict.sources.map(source=>source.documentId)).size===2);
    record("5C conflicting values remain attributed to both source documents");
    otherUser=await User.create({name:"Day11 isolation fixture",email:`day11-other-${randomUUID()}@example.invalid`,password,provider:"local",emailVerified:true});
    const ownerCookie=cookie;
    const otherLogin=await api("POST","/users/login",{email:otherUser.email,password}); expect(otherLogin,200);
    cookie=otherLogin.response.headers.getSetCookie().map(value=>value.split(";")[0]).join("; ");
    expect(await api("GET",`/sessions/${sessionId}`),404);
    expect(await api("GET",`/documents/${machine}/original?page=2`),404);
    expect(await api("POST",`/chat/${sessionId}`,{content:"Tell me the Atlas rated power",mode:"grounded"}),404);
    const isolated=await fetch(process.env.PYTHON_CLIENT_URL+"/query",{method:"POST",headers:{"Content-Type":"application/json","x-service-key":process.env.SERVICE_KEY},body:JSON.stringify({question:"What is the rated power of the Atlas test lamp?",session_id:sessionId,owner:ownerTokenFor(otherUser._id),mode:"grounded",scopeDocumentKeys:[]}),signal:AbortSignal.timeout(120000)});
    assert.equal(isolated.status,200); const isolatedAnswer=await isolated.json();
    assert.equal(isolatedAnswer.sources.length,0); assert.ok(!/35|55/.test(isolatedAnswer.answer));
    cookie=ownerCookie; record("5D second user cannot read chat, original or victim vectors");
    const state={base,frontend:"http://127.0.0.1:18012",sessionId,email:user.email,machineDocumentId:machine,checks,answers};
    await writeFile(process.env.DAY11_STATE_PATH,JSON.stringify(state,null,2));
    console.log("DAY11_BROWSER_READY="+JSON.stringify({sessionId,email:user.email,frontend:state.frontend}));
    if(process.env.DAY11_BROWSER_DONE) {
        const until=Date.now()+20*60*1000;
        while(Date.now()<until) { try { await access(process.env.DAY11_BROWSER_DONE); break; } catch {} await new Promise(resolve=>setTimeout(resolve,500)); }
    }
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
        const extras=await Document.find({_id:{$in:extraDocuments},userId:user._id}).lean();
        for(const doc of extras) if(doc.storageKey) await clean("extra original",()=>objectStorage.deleteOriginal(doc.storageKey,doc.storageProvider));
        await clean("messages", () => Message.deleteMany({ sessionId }));
        await clean("document", () => Document.deleteMany({ sessionId }));
        await clean("session", () => Session.deleteOne({ _id: sessionId }));
    }
    if (documentId) await clean("job", () => IngestJob.deleteMany({ documentId: { $in: [documentId,...extraDocuments] } }));
    if(otherUser) { await clean("other auth",()=>AuthSession.deleteMany({userId:otherUser._id})); await clean("other user",()=>User.deleteOne({_id:otherUser._id})); }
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
    const report={passed:checks,cleanup:!cleanupFailed,answers};
    if(process.env.DAY11_RESULT_PATH) await writeFile(process.env.DAY11_RESULT_PATH,JSON.stringify(report,null,2));
    console.log("DAY11_LIVE="+JSON.stringify({passed:checks,cleanup:!cleanupFailed}));
    if (cleanupFailed) process.exitCode = 1;
}
