// controllers/chat.controller.js
import mongoose from "mongoose";
import { Message } from "../models/message.models.js";
import { Session } from "../models/session.models.js";
import { Document } from "../models/document.models.js";
import { routeMessage, fileStatusAnswer } from "../services/message-router.js";
import { ragService } from "../services/rag.services.js";
import { asyncHandler } from "../utils/asyncHandler.js";
import { ApiError } from "../utils/ApiError.js";
import { ApiResponse } from "../utils/ApiResponse.js";

// 🔹 SEND MESSAGE
const HISTORY_FOR_PYTHON = 6; // the prompt uses the last 6 messages
export const sendMessage = asyncHandler(async (req, res) => {
  const { sessionId } = req.params;
  const { content, mode, documentIds, chapter } = req.body;
  if (documentIds !== undefined && (!Array.isArray(documentIds) || documentIds.length > 5 ||
      documentIds.some(id => !mongoose.isValidObjectId(id)))) {
    throw new ApiError(400, "Invalid document scope");
  }
  if (chapter !== undefined && chapter !== "" && !/^[0-9]{1,3}$/.test(String(chapter))) {
    throw new ApiError(400, "Invalid chapter scope");
  }
  const userId = req.user._id;

  if (!content) {
    throw new ApiError(400, "Message content is required");
  }

  // ✅ check session exists & belongs to user
  const session = await Session.findOne({ _id: sessionId, userId });
  if (!session) {
    throw new ApiError(404, "Session not found");
  }

  // Persist the mode the user was using so the next page load restores it
  if (session.lastMode !== (mode || "grounded")) {
    session.lastMode = mode || "grounded";
    await session.save({ validateBeforeSave: false });
  }

  // F7: the last few messages BEFORE this one. Python uses them only when its Redis cache
  // is empty (1-hour TTL), so follow-ups keep their context. Read before saving the new message.
  const prior = await Message.find({ sessionId }).sort({ _id: -1 }).limit(HISTORY_FOR_PYTHON);
  const history = prior.reverse().map((m) => ({ role: m.role, content: m.content }));

  // ✅ 1. Save USER message
  const userMessage = await Message.create({
    sessionId,
    role: "user",
    content
  });

  // Auto-title the session from the first user message
  if (session.title === "New Session") {
    session.title = content.length > 50 ? content.slice(0, 50) + "…" : content;
    await session.save({ validateBeforeSave: false });
  }

  // ✅ 2. Call RAG service (Python client)
  // F2: on failure save no assistant message and remove the user message,
  // so a retry doesn't leave a duplicate question in the history.
  let ragResponse;
  try {
    const route = routeMessage(content);
    if (route === "file_status") {
      const docs = await Document.find({ sessionId, userId }).select("filename status").lean();
      ragResponse = { answer: fileStatusAnswer(docs), sources: [], confidence: null,
        mode: mode === "extended" ? "extended" : "grounded" };
    } else if (route === "greeting") {
      ragResponse = { answer: "Hi! I can help with your study materials. Upload a file or ask me a question.",
        sources: [], confidence: null, mode: mode === "extended" ? "extended" : "grounded" };
    } else ragResponse = await ragService.query({
      question: content,
      sessionId,
      userId,
      mode: mode || "grounded",
      history,
      documentIds: documentIds || [], chapter: chapter || null
    });
  } catch (err) {
    console.error("RAG query failed:", err.message);
    await Message.deleteOne({ _id: userMessage._id });
    throw new ApiError(502, "Could not generate an answer. Please try again.");
  }

  // ✅ 3. Save ASSISTANT message
  const assistantMessage = await Message.create({
    sessionId,
    role: "assistant",
    content: ragResponse.answer,
    sources: ragResponse.sources || [],
    confidence: ragResponse.confidence,
    mode: ragResponse.mode
  });

  // ✅ 4. Return response
  return res.status(200).json(
    new ApiResponse(200, {
      userMessage,
      assistantMessage,
      answer: ragResponse.answer,
      sources: ragResponse.sources || [],
      confidence: ragResponse.confidence,
      mode: ragResponse.mode
    }, "Message processed successfully")
  );
});


// 🔹 GET CHAT HISTORY
// F16: newest page first from the DB, returned oldest-to-newest. `data` stays an array so the
// frontend is unchanged; `hasMore` / `nextCursor` let a client load older pages with ?before=<id>.
const DEFAULT_PAGE = 50;
const MAX_PAGE = 100;

export const getChatHistory = asyncHandler(async (req, res) => {
  const { sessionId } = req.params;
  const userId = req.user._id;

  const parsed = parseInt(req.query?.limit, 10);
  const limit = Number.isNaN(parsed) ? DEFAULT_PAGE : Math.min(Math.max(parsed, 1), MAX_PAGE);
  const before = req.query?.before;
  if (before !== undefined && !mongoose.isValidObjectId(before)) {
    throw new ApiError(400, "Invalid cursor");
  }

  // check session ownership
  const session = await Session.findOne({ _id: sessionId, userId });
  if (!session) {
    throw new ApiError(404, "Session not found");
  }

  const filter = { sessionId };
  if (before) filter._id = { $lt: before };

  const rows = await Message.find(filter).sort({ _id: -1 }).limit(limit + 1);
  const hasMore = rows.length > limit;
  const page = rows.slice(0, limit).reverse();
  const nextCursor = hasMore ? String(page[0]._id) : null;

  return res.status(200).json({
    ...new ApiResponse(200, page, "Chat history fetched"),
    hasMore,
    nextCursor,
  });
});


