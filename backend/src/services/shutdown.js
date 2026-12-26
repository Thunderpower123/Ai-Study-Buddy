// Stop accepting work, drain active work, then close shared dependencies.
export function installShutdown({ drain, disconnect, timeoutMs = 35000, signals = process,
    exit = code => process.exit(code), log = console }) {
    let pending;
    const shutdown = () => {
        if (pending) return pending;
        const deadline = setTimeout(() => { log.error("Shutdown deadline exceeded"); exit(1); }, timeoutMs);
        deadline.unref?.();
        pending = (async () => {
            try { await drain(); await disconnect(); process.exitCode = 0; }
            catch (error) { log.error("Shutdown failed:", error.message); process.exitCode = 1; }
            finally { clearTimeout(deadline); }
        })();
        return pending;
    };
    for (const signal of ["SIGINT", "SIGTERM"]) signals.on(signal, shutdown);
    return shutdown;
}
