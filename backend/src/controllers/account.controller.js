import { OAuth2Client } from "google-auth-library";
import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import { cookieOptions } from "../config/cookies.js";
import { User } from "../models/user.models.js";
import { Session } from "../models/session.models.js";
import { UserProfile } from "../models/userprofile.models.js";
import { StudentDetails } from "../models/studentdetails.models.js";
import { EmailToken } from "../models/email-token.models.js";
import { AuthSession } from "../models/auth-session.models.js";
import { revokeAllSessions } from "../services/auth-session.service.js";
import { purgeSession } from "../services/session-purge.service.js";

const client = new OAuth2Client(process.env.GOOGLE_CLIENT_ID);
const FRESH_SIGN_IN_SECONDS = 300;

// A signed-in cookie is not enough to delete an account: the owner proves identity again
async function reauthenticate(user, { password, idToken } = {}) {
    if (user.password && typeof password === "string") return user.isPasswordCorrect(password);
    if (!user.googleId || typeof idToken !== "string") return false;
    try {
        const ticket = await client.verifyIdToken({ idToken, audience: process.env.GOOGLE_CLIENT_ID });
        const { sub, iat } = ticket.getPayload();
        return sub === user.googleId && Date.now() / 1000 - iat < FRESH_SIGN_IN_SECONDS;
    } catch {
        return false;
    }
}

export const deleteAccount = asyncHandler(async (req, res) => {
    const user = await User.findById(req.user._id);
    if (!user) throw new ApiError(404, "Account not found");
    // 403, not 401: a 401 would make the frontend try a token refresh
    if (!await reauthenticate(user, req.body)) throw new ApiError(403, "Confirm your password or sign in with Google again");

    // Sign out other devices first. This one stays, so a failed delete can be retried.
    await revokeAllSessions(user._id, req.sessionId);

    const sessions = await Session.find({ userId: user._id }).select("_id").lean();
    for (const session of sessions) await purgeSession(session._id);

    await UserProfile.deleteMany({ userId: user._id });
    await StudentDetails.deleteMany({ userId: user._id });
    await EmailToken.deleteMany({ userId: user._id });
    await AuthSession.deleteMany({ userId: user._id });
    await User.findByIdAndDelete(user._id);

    res
        .clearCookie("accessToken", cookieOptions())
        .clearCookie("refreshToken", cookieOptions())
        .status(200)
        .json(new ApiResponse(200, {}, "Account deleted"));
});
