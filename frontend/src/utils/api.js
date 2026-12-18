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

// ── Student Details (first-time onboarding) ──────────────────────────────
export const saveStudentDetails = (data) => API.post("/student-details", data);
export const getStudentDetails  = ()     => API.get("/student-details");

// ── Sessions ─────────────────────────────────────────────────────────────
export const createSession  = ()    => API.post("/sessions");
export const getAllSessions  = ()    => API.get("/sessions");
export const getSession     = (id)  => API.get(`/sessions/${id}`);
export const deleteSession  = (id)  => API.delete(`/sessions/${id}`);

// ── Documents ────────────────────────────────────────────────────────────
export const uploadDocument = (sessionId, formData) =>
  API.post(`/sessions/${sessionId}/documents`, formData, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: 600_000,
    maxBodyLength: Infinity,
    maxContentLength: Infinity,
  });
export const listDocuments  = (sessionId) => API.get(`/sessions/${sessionId}/documents`);
export const deleteDocument = (docId)     => API.delete(`/documents/${docId}`);

// ── Chat ─────────────────────────────────────────────────────────────────
export const sendMessage    = (sessionId, data) => API.post(`/chat/${sessionId}`, data);
export const getChatHistory = (sessionId)       => API.get(`/chat/${sessionId}`);

// ── Profile ──────────────────────────────────────────────────────────────
export const getProfile    = ()     => API.get("/profile");
export const updateProfile = (data) => API.put("/profile", data);

export default API;
