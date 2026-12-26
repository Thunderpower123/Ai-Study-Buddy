// C6: per-user daily question quota. Resets at midnight IST.
const IST_OFFSET_MS = 5.5 * 60 * 60 * 1000;
const TTL_SEC = 2 * 24 * 60 * 60;
const memory = new Map();

export const dayKey = (now = Date.now()) => new Date(now + IST_OFFSET_MS).toISOString().slice(0, 10);

const limit = () => Number(process.env.QUESTIONS_PER_DAY) || 100;
const keyFor = (userId) => `quota:q:${dayKey()}:${userId}`;

// Check and increment in one script, so parallel requests cannot pass the limit
const TAKE = `
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
if used >= tonumber(ARGV[1]) then return 0 end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], ARGV[2])
return 1
`;
const REFUND = `
if tonumber(redis.call('GET', KEYS[1]) or '0') > 0 then redis.call('DECR', KEYS[1]) end
return 1
`;

async function redisEval(script, key, ...args) {
    const url = process.env.UPSTASH_REDIS_REST_URL;
    const token = process.env.UPSTASH_REDIS_REST_TOKEN;
    if (!url || !token) return null;
    try {
        const response = await fetch(url, {
            method: "POST",
            headers: { Authorization: `Bearer ${token}` },
            body: JSON.stringify(["EVAL", script, 1, key, ...args]),
            signal: AbortSignal.timeout(2000),
        });
        if (!response.ok) throw new Error(`Redis returned ${response.status}`);
        const { result } = await response.json();
        if (typeof result !== "number") throw new Error("Redis command failed");
        return result;
    } catch (error) {
        console.warn("Quota falling back to memory:", error.message);
        return null;
    }
}

export async function takeQuestion(userId) {
    const key = keyFor(userId);
    const result = await redisEval(TAKE, key, limit(), TTL_SEC);
    if (result !== null) return { allowed: result === 1 };
    const used = memory.get(key) ?? 0;
    if (used >= limit()) return { allowed: false };
    memory.set(key, used + 1);
    return { allowed: true };
}

export async function refundQuestion(userId) {
    const key = keyFor(userId);
    if ((await redisEval(REFUND, key)) !== null) return;
    const used = memory.get(key) ?? 0;
    if (used > 0) memory.set(key, used - 1);
}
