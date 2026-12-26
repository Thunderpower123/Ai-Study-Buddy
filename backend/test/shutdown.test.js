import assert from "node:assert/strict";
import { test } from "node:test";
import { EventEmitter } from "node:events";
import { installShutdown } from "../src/services/shutdown.js";
import { startIngestWorker } from "../src/services/ingest-worker.js";

test("C31 duplicate signals drain once before disconnecting", async () => {
    const order = []; let release;
    const gate = new Promise(resolve => { release = resolve; });
    const signals = new EventEmitter();
    const shutdown = installShutdown({ signals, drain: async () => { order.push("drain"); await gate; }, disconnect: async () => order.push("disconnect") });
    signals.emit("SIGTERM"); signals.emit("SIGTERM"); signals.emit("SIGINT");
    assert.deepEqual(order, ["drain"]);
    release(); await shutdown();
    assert.deepEqual(order, ["drain", "disconnect"]);
});
test("C31 worker stop waits for active work and schedules nothing else", async () => {
    let release, started; let calls = 0;
    const gate = new Promise(resolve => { release = resolve; });
    const start = new Promise(resolve => { started = resolve; });
    const keepAlive = setTimeout(() => {}, 1000);
    try {
        const stop = startIngestWorker({ intervalMs: 1, processJob: async () => { calls++; started(); await gate; } });
        await start;
        let stopped = false; const stopping = stop().then(() => { stopped = true; });
        await new Promise(resolve => setTimeout(resolve, 10));
        assert.equal(stopped, false); assert.equal(calls, 1);
        release(); await stopping;
        await new Promise(resolve => setTimeout(resolve, 10));
        assert.equal(calls, 1);
    } finally { clearTimeout(keepAlive); }
});
