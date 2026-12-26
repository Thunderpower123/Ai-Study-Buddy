import crypto from "node:crypto";

// Token bucket: holds up to `limit` tokens and refills `limit` tokens every `windowSec`.
// Each allowed request takes one token.
const memory = new Map();

function memoryTake(key, limit, windowSec) {
    const now = Date.now();
    const perMs = limit / (windowSec * 1000);
    // A bucket idle for a whole window is full again, so it can be dropped
    if (memory.size > 10_000) for (const [k, v] of memory) if (v.expiresAt <= now) memory.delete(k);
    const bucket = memory.get(key) ?? { tokens: limit, at: now };
    let tokens = Math.min(limit, bucket.tokens + Math.max(0, now - bucket.at) * perMs);
    const allowed = tokens >= 1;
    if (allowed) tokens -= 1;
    memory.set(key, { tokens, at: now, expiresAt: now + windowSec * 1000 });
    return { allowed, retryAfter: allowed ? 0 : Math.ceil((1 - tokens) / perMs / 1000) };
}

// The same steps as one Lua script, so two requests cannot spend the same token
const SCRIPT = `
local limit, window, now = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
local per_ms = limit / (window * 1000)
local state = redis.call('HMGET', KEYS[1], 'tokens', 'at')
local tokens = tonumber(state[1]) or limit
local at = tonumber(state[2]) or now
tokens = math.min(limit, tokens + math.max(0, now - at) * per_ms)
local allowed, retry = 0, 0
if tokens >= 1 then
  allowed, tokens = 1, tokens - 1
else
  retry = math.ceil((1 - tokens) / per_ms / 1000)
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'at', now)
redis.call('EXPIRE', KEYS[1], window)
return {allowed, retry}
`;

async function redisTake(url, token, key, limit, windowSec) {
    const response = await fetch(url, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify(["EVAL", SCRIPT, 1, key, limit, windowSec, Date.now()]),
        signal: AbortSignal.timeout(2000),
    });
    if (!response.ok) throw new Error(`Redis returned ${response.status}`);
    const { result } = await response.json();
    if (!Array.isArray(result)) throw new Error("Redis command failed");
    return { allowed: result[0] === 1, retryAfter: result[1] };
}

export const rateLimitStore = {
    async take(key, limit, windowSec) {
        const url = process.env.UPSTASH_REDIS_REST_URL;
        const token = process.env.UPSTASH_REDIS_REST_TOKEN;
        if (url && token) {
            try {
                return await redisTake(url, token, key, limit, windowSec);
            } catch (error) {
                // Limits become per process, but nobody is locked out by a Redis outage
                console.warn("Rate limit falling back to memory:", error.message);
            }
        }
        return memoryTake(key, limit, windowSec);
    },
};

// by: "ip", "email", "ip+email" or "user" (after verifyJWT). Identifiers are hashed before they reach Redis.
export function rateLimit({ name, limit, windowSec, by = "ip" }) {
    return async (req, res, next) => {
        const email = typeof req.body?.email === "string" ? req.body.email.trim().toLowerCase() : "";
        if (by === "email" && !email) return next(); // the controller rejects the missing field
        const who = by === "user" ? String(req.user._id) : by === "ip" ? req.ip : by === "email" ? email : `${req.ip}|${email}`;
        const key = `tb:${name}:${crypto.createHash("sha256").update(String(who)).digest("hex").slice(0, 32)}`;
        const { allowed, retryAfter } = await rateLimitStore.take(key, limit, windowSec);
        if (allowed) return next();
        res.set("Retry-After", String(Math.max(retryAfter, 1)));
        return res.status(429).json({ success: false, message: "Too many attempts. Try again later." });
    };
}
