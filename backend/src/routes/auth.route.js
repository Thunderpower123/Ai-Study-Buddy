import { Router } from "express";
import {
    registerUser,
    loginUser,
    logoutUser,
    refreshAccessToken,
    getCurrentUser,
    googleLogin,
    changePassword,
    verifyEmail,
    resendVerification,
    forgotPassword,
    resetPassword,
} from "../controllers/auth.controller.js";
import { deleteAccount } from "../controllers/account.controller.js";
import { verifyJWT } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rate-limit.js";

const router = Router();

// Per-IP limits are generous because a campus can share one address
const MIN15 = 15 * 60;
const HOUR = 60 * 60;
const byIp = (name, limit, windowSec) => rateLimit({ name, limit, windowSec });
// These send mail, so each address is also capped
const mailLimits = (name) => [byIp(`${name}-ip`, 30, HOUR), rateLimit({ name: `${name}-email`, limit: 3, windowSec: HOUR, by: "email" })];

router.post("/register", mailLimits("register"), registerUser);
// ip+email, so one person guessing cannot lock the owner out from elsewhere
router.post("/login", byIp("login-ip", 100, MIN15), rateLimit({ name: "login", limit: 10, windowSec: MIN15, by: "ip+email" }), loginUser);
router.post("/google", byIp("google", 60, MIN15), googleLogin);
router.post("/verify-email", byIp("verify", 30, MIN15), verifyEmail);
router.post("/resend-verification", mailLimits("resend"), resendVerification);
router.post("/forgot-password", mailLimits("forgot"), forgotPassword);
router.post("/reset-password", byIp("reset", 20, MIN15), resetPassword);
router.post("/refresh", refreshAccessToken);
router.post("/logout", verifyJWT, logoutUser);
router.get("/me", verifyJWT, getCurrentUser);
router.put("/change-password", verifyJWT, changePassword);
// Asks for the password, so guessing is limited here too
router.delete("/account", verifyJWT, byIp("delete-account", 10, MIN15), deleteAccount);

export default router;
