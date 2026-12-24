import crypto from "node:crypto";
import { EmailToken } from "../models/email-token.models.js";
import { mailer } from "./mailer.service.js";

const hashToken = (token) => crypto.createHash("sha256").update(token).digest("hex");

const KINDS = {
    verify: { path: "verify-email", minutes: 24 * 60, subject: "Verify your AcadAI email", lead: "Confirm your email to start using AcadAI" },
    reset: { path: "reset-password", minutes: 30, subject: "Reset your AcadAI password", lead: "Set a new password" },
};

// A new link replaces any older one for the same purpose.
export async function sendAccountLink(user, purpose) {
    const kind = KINDS[purpose];
    const token = crypto.randomBytes(32).toString("hex");
    await EmailToken.deleteMany({ userId: user._id, purpose });
    await EmailToken.create({
        userId: user._id, purpose, tokenHash: hashToken(token),
        expiresAt: new Date(Date.now() + kind.minutes * 60_000),
    });
    // The token sits after '#', so browsers do not send it to servers or in referrers
    const link = `${process.env.APP_URL || "http://localhost:5173"}/${kind.path}#token=${token}`;
    await mailer.send({
        to: user.email, subject: kind.subject,
        text: `${kind.lead}:\n${link}\n\nThe link works once. If you did not ask for this, ignore this email.`,
    });
}

// Returns the user id and spends the token, or null.
export async function consumeToken(token, purpose) {
    if (typeof token !== "string" || !token) return null;
    const row = await EmailToken.findOneAndDelete({ tokenHash: hashToken(token), purpose, expiresAt: { $gt: new Date() } });
    return row?.userId ?? null;
}
