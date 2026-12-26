// backend/src/routes/chat.route.js
import express from "express";
import { sendMessage, getChatHistory } from "../controllers/chat.controller.js";
import { verifyJWT } from "../middleware/auth.middleware.js";
import { rateLimit } from "../middleware/rate-limit.js";

const router = express.Router();

// POST → send message + get AI response
router.post("/chat/:sessionId", verifyJWT,
  rateLimit({ name: "chat", limit: 20, windowSec: 60, by: "user" }), sendMessage);

// GET → full chat history
router.get("/chat/:sessionId", verifyJWT, getChatHistory);

export default router;
