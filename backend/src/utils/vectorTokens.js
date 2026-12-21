import { createHmac } from "node:crypto";

// C1: only opaque, domain-separated tokens leave Node. Rotating this secret
// requires re-ingesting vectors in the current index.
function token(kind, value) {
    const secret = process.env.OWNER_TOKEN_SECRET;
    if (!secret || !value) throw new Error("Vector token setting is missing");
    return createHmac("sha256", secret)
        .update(`${kind}:${value.toString()}`)
        .digest("hex");
}

export const ownerTokenFor = (userId) => token("owner", userId);
