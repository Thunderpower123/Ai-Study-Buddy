// frontend/src/utils/api.js
import axios from "axios";
import { attachRefreshInterceptor } from "./refreshInterceptor.js";

// In development, VITE_API_URL is not set so the Vite proxy
// forwards all /api/* requests to http://localhost:8000.
// In production (Vercel), set VITE_API_URL to the deployed backend URL.
const API = axios.create({
  baseURL: import.meta.env.VITE_API_URL
    ? `${import.meta.env.VITE_API_URL}/api`
    : "/api",              // relative → handled by Vite proxy in dev
  withCredentials: true,   // sends JWT httpOnly cookie automatically
  timeout: 600_000,
  maxBodyLength: Infinity,
  maxContentLength: Infinity,
});

// F26: refresh an expired access token once and retry; on failure tell the app to log out.
// AuthContext registers the handler (kept here as a setter to avoid a circular import).
let authFailureHandler = () => {};
export const setAuthFailureHandler = (fn) => { authFailureHandler = fn; };
attachRefreshInterceptor(API, { onAuthFailure: () => authFailureHandler() });

// ── Auth ─────────────────────────────────────────────────────────────────
export const registerUser   = (data)       => API.post("/users/register", data);
export const loginUser      = (data)       => API.post("/users/login", data);
// Backend expects { idToken } — pass the raw credential string directly
export const googleLogin    = (credential) => API.post("/users/google", { idToken: credential });
export const logoutUser     = ()           => API.post("/users/logout");
export const getCurrentUser = ()           => API.get("/users/me");
export const changePassword = (data)       => API.put("/users/change-password", data);
// Body is { password } or { idToken }
export const deleteAccount  = (proof)      => API.delete("/users/account", { data: proof });
export const verifyEmail        = (token)  => API.post("/users/verify-email", { token });
export const resendVerification = (email)  => API.post("/users/resend-verification", { email });
export const forgotPassword     = (email)  => API.post("/users/forgot-password", { email });
export const resetPassword      = (token, password) => API.post("/users/reset-password", { token, password });

// ── Student Details (first-time onboarding) ──────────────────────────────
export const saveStudentDetails = (data) => API.post("/student-details", data);
export const getStudentDetails  = ()     => API.get("/student-details");

// ── Sessions ─────────────────────────────────────────────────────────────
export const createSession  = ()    => API.post("/sessions");
export const getAllSessions  = ()    => API.get("/sessions");
export const getSession     = (id)  => API.get(`/sessions/${id}`);
export const deleteSession  = (id)  => API.delete(`/sessions/${id}`);

// ── Documents ────────────────────────────────────────────────────────────
export const getUploadLimits = () => API.get("/documents/upload-limits");
export const requestUploadUrl = (sessionId, file) =>
  API.post(`/sessions/${sessionId}/documents/presign`, file);
export const putOriginal = async ({ method, uploadUrl, fields, contentType }, file) => {
  // File bytes go straight from the browser to the selected storage provider.
  if (method === "PUT") {
    const response = await fetch(uploadUrl, {
      method: "PUT", headers: { "Content-Type": contentType }, body: file,
    });
    if (!response.ok) throw new Error("Object storage upload failed");
    return;
  }
  if (method !== "POST") throw new Error("Unsupported upload method");
  // Cloudinary's API secret stays on Node; the browser receives signed fields.
  const chunked = file.size > 100 * 1024 * 1024;
  const chunkSize = 20 * 1024 * 1024;
  const uploadId = chunked ? crypto.randomUUID() : null;
  for (let start = 0; start < file.size; start += chunked ? chunkSize : file.size) {
    const end = Math.min(start + (chunked ? chunkSize : file.size), file.size);
    const body = new FormData();
    for (const [key, value] of Object.entries(fields)) body.append(key, String(value));
    body.append("file", file.slice(start, end), file.name);
    const headers = chunked ? {
      "X-Unique-Upload-Id": uploadId,
      "Content-Range": `bytes ${start}-${end - 1}/${file.size}`,
    } : {};
    const response = await fetch(uploadUrl, { method: "POST", headers, body });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error?.message || "Cloudinary upload failed");
    if (chunked && end === file.size && result.done !== true) {
      throw new Error("Cloudinary did not confirm the completed upload");
    }
  }
};
export const completeUpload = (documentId) =>
  API.post(`/documents/${documentId}/complete`, {}, { timeout: 600_000 });
export const listDocuments  = (sessionId) => API.get(`/sessions/${sessionId}/documents`);
export const deleteDocument = (docId)     => API.delete(`/documents/${docId}`);

// ── Chat ─────────────────────────────────────────────────────────────────
export const sendMessage    = (sessionId, data) => API.post(`/chat/${sessionId}`, data);
export const getChatHistory = (sessionId)       => API.get(`/chat/${sessionId}`);

// ── Profile ──────────────────────────────────────────────────────────────
export const getProfile    = ()     => API.get("/profile");
export const updateProfile = (data) => API.put("/profile", data);

export default API;
