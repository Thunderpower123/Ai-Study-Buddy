import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";
import { Session } from "../models/session.models.js";
import { purgeSession } from "../services/session-purge.service.js";

// 🔹 Create
export const createSession = asyncHandler(async (req, res) => {
    const session = await Session.create({
        userId: req.user._id,
        title: "New Session",
    });

    return res.status(201).json(new ApiResponse(201, session));
});

// 🔹 Get all
export const getAllSessions = asyncHandler(async (req, res) => {
    const sessions = await Session.find({ userId: req.user._id }).sort({ createdAt: -1 });
    return res.status(200).json(new ApiResponse(200, sessions));
});

// 🔹 Get one
export const getSessionById = asyncHandler(async (req, res) => {
    // Ownership check — users can only read their own sessions
    const session = await Session.findOne({ _id: req.params.id, userId: req.user._id });

    if (!session) throw new ApiError(404, "Session not found");

    return res.status(200).json(new ApiResponse(200, session));
});

// 🔹 Delete (CASCADE)
export const deleteSession = asyncHandler(async (req, res) => {
    const sessionId = req.params.id;

    // Ownership check — must verify before doing any destructive operations
    const session = await Session.findOne({ _id: sessionId, userId: req.user._id });
    if (!session) throw new ApiError(404, "Session not found");

    await purgeSession(sessionId);

    return res.status(200).json(new ApiResponse(200, {}, "Session deleted"));
});
