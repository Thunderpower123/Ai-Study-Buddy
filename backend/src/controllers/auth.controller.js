import { asyncHandler } from "../utils/asyncHandler.js";
import { User } from "../models/user.models.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import jwt from "jsonwebtoken";
import { OAuth2Client } from "google-auth-library";
import { sendAccountLink, consumeToken } from "../services/account-email.service.js";
import { cookieOptions, tokenCookieOptions } from "../config/cookies.js";
import { startSession, rotateSession, revokeSession, revokeAllSessions } from "../services/auth-session.service.js";

const client = new OAuth2Client(process.env.GOOGLE_CLIENT_ID);

const sendTokens = (res, { accessToken, refreshToken }) => {
    res.cookie("accessToken", accessToken, tokenCookieOptions(accessToken));
    if (refreshToken) res.cookie("refreshToken", refreshToken, tokenCookieOptions(refreshToken));
    return res;
};

// Sent after the response, so timing does not reveal whether an address exists
const mailLink = (user, purpose) =>
    sendAccountLink(user, purpose).catch((error) => console.error(`${purpose} email failed:`, error.message));

const findByEmail = (email) =>
    typeof email === "string" && email.trim() ? User.findOne({ email: email.trim().toLowerCase() }) : null;

// ---------------- REGISTER ----------------
export const registerUser = asyncHandler(async (req, res) => {
    const { name, email, password } = req.body;

    if (!name || !email || !password) {
        return res.status(400).json({ success: false, message: "All fields are required" });
    }

    const existingUser = await User.findOne({ email });
    if (existingUser) {
        return res.status(409).json({ success: false, message: "Email already registered" });
    }

    const user = await User.create({ name, email, password, provider: "local" });
    const createdUser = await User.findById(user._id).select("-password -refreshToken");

    res.status(201).json(new ApiResponse(201, createdUser, "Check your email to verify your account"));
    await mailLink(user, "verify");
});

// ---------------- LOGIN ----------------
export const loginUser = asyncHandler(async (req, res) => {
    const { email, password } = req.body;

    const user = await User.findOne({ email });
    if (!user) {
        return res.status(401).json({ success: false, message: "Invalid credentials" });
    }
    if (!user.password) {
        return res.status(400).json({ success: false, message: "Please login using Google" });
    }

    const isMatch = await user.isPasswordCorrect(password);
    if (!isMatch) {
        return res.status(401).json({ success: false, message: "Invalid credentials" });
    }

    // Checked after the password, so only the account owner learns the state
    if (!user.emailVerified) {
        return res.status(403).json({ success: false, code: "EMAIL_NOT_VERIFIED", message: "Verify your email before signing in" });
    }

    user.lastLogin = new Date();
    await user.save({ validateBeforeSave: false });

    const tokens = await startSession(user, req.headers["user-agent"]);
    const loggedUser = await User.findById(user._id).select("-password -refreshToken");

    sendTokens(res, tokens)
        .status(200)
        .json(new ApiResponse(200, loggedUser, "Login successful"));
});

// ---------------- LOGOUT ----------------
export const logoutUser = asyncHandler(async (req, res) => {
    await revokeSession(req.sessionId);
    res
        .clearCookie("accessToken", cookieOptions())
        .clearCookie("refreshToken", cookieOptions())
        .status(200)
        .json(new ApiResponse(200, {}, "Logged out successfully"));
});

// ---------------- REFRESH ----------------
export const refreshAccessToken = asyncHandler(async (req, res) => {
    const incomingToken = req.cookies?.refreshToken || req.body?.refreshToken;
    if (!incomingToken) {
        return res.status(401).json({ success: false, message: "Unauthorized" });
    }

    let decoded;
    try {
        decoded = jwt.verify(incomingToken, process.env.REFRESH_TOKEN_SECRET);
    } catch {
        return res.status(401).json({ success: false, message: "Invalid or expired refresh token" });
    }

    const user = await User.findById(decoded._id);
    // Tokens issued before device sessions have no sid: those users sign in once more
    const tokens = user && decoded.sid ? await rotateSession(user, decoded.sid, incomingToken) : null;
    if (!tokens) {
        return res.status(401).json({ success: false, message: "Invalid refresh token" });
    }

    sendTokens(res, tokens)
        .status(200)
        .json(new ApiResponse(200, {}, "Token refreshed"));
});

// ---------------- CURRENT USER ----------------
export const getCurrentUser = asyncHandler(async (req, res) => {
    return res.status(200).json({ success: true, user: req.user });
});

// ---------------- CHANGE PASSWORD ----------------
export const changePassword = asyncHandler(async (req, res) => {
    const { currentPassword, newPassword } = req.body;

    if (!currentPassword || !newPassword) {
        return res.status(400).json({ success: false, message: "Both passwords are required" });
    }
    if (newPassword.length < 8) {
        return res.status(400).json({ success: false, message: "New password must be at least 8 characters" });
    }

    const user = await User.findById(req.user._id);

    if (!user.password) {
        return res.status(400).json({ success: false, message: "Google accounts cannot change password here" });
    }

    const isMatch = await user.isPasswordCorrect(currentPassword);
    if (!isMatch) {
        return res.status(401).json({ success: false, message: "Current password is incorrect" });
    }

    user.password = newPassword;
    await user.save();
    await revokeAllSessions(user._id, req.sessionId);

    return res.status(200).json(new ApiResponse(200, {}, "Password changed successfully"));
});

// ---------------- GOOGLE LOGIN ----------------
export const googleLogin = asyncHandler(async (req, res) => {
    const { idToken } = req.body;

    const ticket = await client.verifyIdToken({
        idToken,
        audience: process.env.GOOGLE_CLIENT_ID
    });

    const payload = ticket.getPayload();
    const { sub, email, name, picture, email_verified } = payload;

    if (!email_verified) {
        return res.status(400).json({ success: false, message: "Google email not verified" });
    }

    // F5: match the Google id first, then the email. Linking never changes `provider`.
    const address = email.toLowerCase();
    let user = await User.findOne({ googleId: sub }) || await User.findOne({ email: address });

    if (!user) {
        user = await User.create({ name, email: address, googleId: sub, profilePicture: picture, provider: "google", emailVerified: true });
    } else if (!user.googleId) {
        user.googleId = sub;
        user.profilePicture = picture;   // sync Google avatar on first Google login for existing email
        if (!user.emailVerified) {
            // Nobody proved they own this address when the password was set, so it cannot be trusted
            user.password = undefined;
            user.emailVerified = true;
            await revokeAllSessions(user._id);
        }
        await user.save({ validateBeforeSave: false });
    } else if (!user.emailVerified && user.email === address) {
        user.emailVerified = true;
        await user.save({ validateBeforeSave: false });
    }

    const tokens = await startSession(user, req.headers["user-agent"]);
    const loggedUser = await User.findById(user._id).select("-password -refreshToken");

    sendTokens(res, tokens)
        .status(200)
        .json(new ApiResponse(200, loggedUser, "Google login successful"));
});

// ---------------- EMAIL VERIFICATION AND PASSWORD RESET ----------------
const badLink = (res) =>
    res.status(400).json({ success: false, message: "This link is invalid or has expired" });

export const verifyEmail = asyncHandler(async (req, res) => {
    const userId = await consumeToken(req.body?.token, "verify");
    const user = userId && await User.findById(userId);
    if (!user) return badLink(res);

    user.emailVerified = true;
    await user.save({ validateBeforeSave: false });
    return res.status(200).json(new ApiResponse(200, {}, "Email verified. You can sign in now"));
});

export const resendVerification = asyncHandler(async (req, res) => {
    const user = await findByEmail(req.body?.email);
    res.status(200).json(new ApiResponse(200, {}, "If that account needs verification, a link is on its way"));
    if (user && !user.emailVerified) await mailLink(user, "verify");
});

export const forgotPassword = asyncHandler(async (req, res) => {
    const user = await findByEmail(req.body?.email);
    res.status(200).json(new ApiResponse(200, {}, "If that account exists, a reset link is on its way"));
    if (user) await mailLink(user, "reset");
});

export const resetPassword = asyncHandler(async (req, res) => {
    const { token, password } = req.body || {};
    if (typeof password !== "string" || password.length < 8) {
        return res.status(400).json({ success: false, message: "Password must be at least 8 characters" });
    }
    const userId = await consumeToken(token, "reset");
    const user = userId && await User.findById(userId);
    if (!user) return badLink(res);

    user.password = password;
    user.emailVerified = true;   // the link reached this inbox
    await user.save({ validateBeforeSave: false });
    await revokeAllSessions(user._id);
    return res.status(200).json(new ApiResponse(200, {}, "Password updated. Sign in with the new one"));
});
