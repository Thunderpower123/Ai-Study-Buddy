// backend/src/services/rag.services.js
// This service calls the Python client's /query endpoint.
// It NEVER calls OpenAI directly — the Python client owns all RAG logic.

import { UserProfile } from "../models/userprofile.models.js";
import { StudentDetails } from "../models/studentdetails.models.js";
import { Document } from "../models/document.models.js";
import { ownerTokenFor } from "../utils/vectorTokens.js";
import { ApiError } from "../utils/ApiError.js";

const PYTHON_CLIENT_URL = process.env.PYTHON_CLIENT_URL || "http://localhost:8001";
const SERVICE_KEY = process.env.SERVICE_KEY;

/**
 * Calls Python client /query endpoint.
 * @param {Object} params
 * @param {string} params.question  - The user's message
 * @param {string} params.sessionId - MongoDB session _id (used as Pinecone namespace)
 * @param {string} params.userId    - To fetch UserProfile for prompt injection
 * @param {string} params.mode      - "grounded" | "extended"
 * @param {Array}  params.history   - F7: last messages from MongoDB [{role, content}], used by Python only when its Redis cache is empty
 * @returns {{ answer, sources, confidence, mode }}
 */
const query = async ({ question, sessionId, userId, mode = "grounded", history = [], documentIds = [], chapter = null }) => {
  // Fetch the user's academic profile to inject into the prompt
  const [userProfile, studentDetails] = await Promise.all([
    UserProfile.findOne({ userId }),
    StudentDetails.findOne({ userId }),
  ]);

  let scopeDocumentKeys = [];
  if (documentIds.length) {
    const scoped = await Document.find({ sessionId, userId, _id: { $in: documentIds }, status: "ready" })
      .select("vectorKey").lean();
    if (scoped.length !== new Set(documentIds.map(String)).size) throw new ApiError(400, "Document scope is not available");
    scopeDocumentKeys = scoped.map(doc => doc.vectorKey);
  }

  // Build a profile object to send to Python
  const profile = {
    branch:       userProfile?.branch       || null,
    year:         userProfile?.year         || null,
    university:   userProfile?.university   || null,
    bio:          userProfile?.bio          || null,
    interests:    userProfile?.interests    || [],
    domains:      userProfile?.domains      || [],
    education:    studentDetails?.education || null,
    stream:       studentDetails?.stream    || null,
    courseBranch: studentDetails?.courseBranch || null,
  };

  // AbortController gives us a proper timeout for fetch (fetch has none built-in)
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 120000); // 120s timeout — RAG pipeline (embed + search + GPT) can take 60-90s

  let response;
  let data;
  try {
    response = await fetch(`${PYTHON_CLIENT_URL}/query`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-service-key": SERVICE_KEY,
      },
      body: JSON.stringify({
        question,
        session_id: sessionId.toString(),
        owner: ownerTokenFor(userId),
        user_profile: profile,
        history,
        scopeDocumentKeys, scopeChapter: chapter,
        // Python's QueryRequest accepts "grounded" or "general".
        // The frontend toggle sends "grounded" | "extended" — map "extended" → "general"
        // so Python's prompt_builder receives the correct mode hint.
        mode: mode === "extended" ? "general" : "grounded",
      }),
      signal: controller.signal,
    });
    if (response.ok) data = await response.json();
  } catch (err) {
    if (err.name === "AbortError") {
      throw new ApiError(504, "Answer generation timed out. Please try again.");
    }
    throw err;
  } finally {
    clearTimeout(timeout);
  }

  if ([400, 429, 504].includes(response.status)) {
    // C6: the quota message is written for users, so pass it through
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof body.detail === "string" ? body.detail : "Request could not be completed.");
  }

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`Python client /query failed (${response.status}): ${text}`);
  }


  // F2: Python reports failure as success:false or an empty answer. Never pass it on as an answer.
  if (data.success === false || !data.answer) {
    throw new Error("Python client /query returned no usable answer");
  }

  // Pinecone contains only opaque source keys. Resolve names from MongoDB after
  // Python responds, within the authenticated user's session.
  const sourceKeys = [...new Set((data.sources || []).map(s => s.sourceKey).filter(Boolean))];
  let names = new Map();
  if (sourceKeys.length) {
    const docs = await Document.find({
      sessionId, userId, vectorKey: { $in: sourceKeys },
    }).select("_id vectorKey filename").lean();
    names = new Map(docs.map(doc => [doc.vectorKey, doc]));
  }
  const sources = (data.sources || []).map(source => ({
    filename: names.get(source.sourceKey)?.filename || source.filename || "",
    section: source.section || "",
    ...(names.get(source.sourceKey)?._id ? { documentId: String(names.get(source.sourceKey)._id) } : {}),
    ...(source.pageStart != null ? { pageStart: source.pageStart } : {}),
    ...(source.citation != null ? { citation: source.citation } : {}),
  }));

  // Normalise response shape — Python client returns snake_case
  return {
    answer:     data.answer,
    sources,
    confidence: data.confidence || null,
    mode:       data.mode       || mode,
  };
};

export const ragService = { query };



