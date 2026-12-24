import crypto from "node:crypto";
import jwt from "jsonwebtoken";
import mongoose from "mongoose";
import { AuthSession } from "../models/auth-session.models.js";

// Two tabs can refresh with the same cookie at once; inside this window that is not treated as theft.
const REUSE_GRACE_MS = 10_000;

const hashToken = (token) => crypto.createHash("sha256").update(token).digest("hex");
const expiryOf = (token) => new Date(jwt.decode(token).exp * 1000);

export async function startSession(user, userAgent) {
    const sid = new mongoose.Types.ObjectId();
    const refreshToken = user.generateRefreshToken(sid);
    await AuthSession.create({
        _id: sid, userId: user._id, refreshHash: hashToken(refreshToken),
        expiresAt: expiryOf(refreshToken), userAgent: userAgent?.slice(0, 200),
    });
    return { accessToken: user.generateAccessToken(sid), refreshToken };
}

// Returns null when the token must be rejected. In the grace case there is no new refresh token.
export async function rotateSession(user, sid, incomingToken) {
    const incoming = hashToken(incomingToken);
    const refreshToken = user.generateRefreshToken(sid);
    const now = new Date();
    const live = { _id: sid, userId: user._id, revokedAt: null };

    const rotated = await AuthSession.findOneAndUpdate(
        { ...live, refreshHash: incoming, expiresAt: { $gt: now } },
        { refreshHash: hashToken(refreshToken), previousHash: incoming, rotatedAt: now, expiresAt: expiryOf(refreshToken) },
    );
    if (rotated) return { accessToken: user.generateAccessToken(sid), refreshToken };

    const session = await AuthSession.findOne(live);
    if (!session) return null;
    if (session.previousHash === incoming && now - session.rotatedAt < REUSE_GRACE_MS) {
        return { accessToken: user.generateAccessToken(sid) };
    }
    // A validly signed but already used token: assume it was copied and end this device's session
    await revokeSession(sid);
    return null;
}

export const isSessionActive = async (sid, userId) =>
    Boolean(await AuthSession.exists({ _id: sid, userId, revokedAt: null }));

export const revokeSession = (sid) =>
    AuthSession.updateMany({ _id: sid }, { revokedAt: new Date() });

export const revokeAllSessions = (userId, exceptSid) =>
    AuthSession.updateMany(
        { userId, revokedAt: null, ...(exceptSid && { _id: { $ne: exceptSid } }) },
        { revokedAt: new Date() },
    );
