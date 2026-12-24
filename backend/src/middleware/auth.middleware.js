import jwt from "jsonwebtoken";
import { User } from "../models/user.models.js";
import { isSessionActive } from "../services/auth-session.service.js";
import { asyncHandler } from "../utils/asyncHandler.js";

const verifyJWT = asyncHandler(async (req, res, next) => {
    if (req.method === "OPTIONS") return next();

    const token = req.cookies?.accessToken || req.header("Authorization")?.replace("Bearer ", "");

    if (!token) return res.status(401).json({ success: false, message: "Unauthorized" });

    let decoded;
    try {
        decoded = jwt.verify(token, process.env.ACCESS_TOKEN_SECRET);
    } catch {
        return res.status(401).json({ success: false, message: "Invalid or expired token" });
    }

    // F6: a revoked device loses access immediately, not only when the access token expires
    if (!decoded.sid || !(await isSessionActive(decoded.sid, decoded._id))) {
        return res.status(401).json({ success: false, message: "Session ended" });
    }

    const user = await User.findById(decoded._id).select("-password -refreshToken");
    if (!user) return res.status(401).json({ success: false, message: "User not found" });

    req.user = user;
    req.sessionId = decoded.sid;
    next();
});

export { verifyJWT };
