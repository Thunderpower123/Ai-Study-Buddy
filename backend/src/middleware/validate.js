// C29: a schema for each public API route, checked before auth/database work.
import { ApiError } from "../utils/ApiError.js";
const string = (min = 0, max = 200) => v => typeof v === "string" && v.length >= min && v.length <= max;
const text = (min = 0, max = 200) => v => string(min, max)(v) && (min === 0 || v.trim().length >= min);
const email = v => text(3, 254)(v) && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v);
const id = v => typeof v === "string" && /^[a-f0-9]{24}$/i.test(v);
const list = (check, max) => v => Array.isArray(v) && v.length <= max && v.every(check);
const integer = (min, max, blank = false) => v => (blank && v === "") ||
    ((typeof v === "number" || (typeof v === "string" && /^\d+$/.test(v))) && Number.isSafeInteger(Number(v)) && Number(v) >= min && Number(v) <= max);
const oneOf = values => v => values.includes(v);
const password = string(1, 128), newPassword = string(8, 128), token = string(1, 16384);
const profile = { education: oneOf(["", "UG", "PG", "PhD"]), stream: text(), yearOfPassing: integer(1900, 2200, true),
    courseBranch: text(), branch: text(), year: integer(1, 20, true), university: text(), bio: text(0, 4000),
    interests: list(text(1), 50), domains: list(text(1), 50), linkedinUrl: string(0, 2048), githubUrl: string(0, 2048) };
const routes = [];
function route(method, path, body = {}, required = [], query = {}) {
    const names = [];
    const pattern = path.replace(/:([a-zA-Z]+)/g, (_, name) => { names.push(name); return "([^/]+)"; });
    routes.push({ method, pattern: new RegExp(`^${pattern}/?$`), names, body, required, query });
}
route("POST", "/users/register", { name: text(1, 100), email, password: newPassword }, ["name", "email", "password"]);
route("POST", "/users/login", { email, password }, ["email", "password"]);
route("POST", "/users/google", { idToken: token }, ["idToken"]);
route("POST", "/users/verify-email", { token }, ["token"]);
route("POST", "/users/reset-password", { token, password: newPassword }, ["token", "password"]);
for (const name of ["resend-verification", "forgot-password"]) route("POST", `/users/${name}`, { email }, ["email"]);
route("POST", "/users/refresh", { refreshToken: token });
route("POST", "/users/logout");
route("GET", "/users/me");
route("PUT", "/users/change-password", { currentPassword: password, newPassword }, ["currentPassword", "newPassword"]);
route("DELETE", "/users/account", { password, idToken: token });
route("GET", "/profile"); route("PUT", "/profile", profile);
route("GET", "/student-details");
route("POST", "/student-details", { education: oneOf(["UG", "PG", "PhD"]), stream: text(1),
    yearOfPassing: integer(1900, 2200), courseBranch: text(1), interests: list(text(1), 50) }, ["education", "stream", "yearOfPassing", "courseBranch"]);
route("GET", "/sessions"); route("POST", "/sessions");
for (const method of ["GET", "DELETE"]) route(method, "/sessions/:id");
route("GET", "/documents/upload-limits");
route("GET", "/sessions/:id/documents");
route("POST", "/sessions/:id/documents/presign", { filename: text(1, 255), mimetype: text(1),
    size: v => typeof v === "number" && Number.isSafeInteger(v) && v > 0, visionConsent: v => typeof v === "boolean" }, ["filename", "mimetype", "size"]);
route("POST", "/documents/:id/complete"); route("DELETE", "/documents/:id");
route("GET", "/documents/:id/original", {}, [], { page: integer(1, 100000) });
route("GET", "/chat/:sessionId", {}, [], { before: id, limit: integer(1, 100) });
route("POST", "/chat/:sessionId", { content: text(1, 8000), mode: oneOf(["grounded", "extended"]),
    documentIds: list(id, 5), chapter: v => typeof v === "string" && /^(|[0-9]{1,3})$/.test(v) }, ["content"]);
export function validateApiRequest(req, _res, next) {
    try {
        // Express routers match paths without case sensitivity by default.
        const requestPath = req.path.toLowerCase();
        const schema = routes.find(r => r.method === req.method && r.pattern.test(requestPath));
        if (!schema) return next();
        const fail = field => { throw new ApiError(400, `Invalid ${field}`); };
        const match = requestPath.match(schema.pattern);
        schema.names.forEach((name, i) => { if (!id(match[i + 1])) fail(name); });
        const body = req.body ?? {};
        if (!body || typeof body !== "object" || Array.isArray(body)) fail("request body");
        for (const key of schema.required) if (!Object.hasOwn(body, key)) fail(key);
        for (const [key, value] of Object.entries(body)) if (!Object.hasOwn(schema.body, key) || !schema.body[key](value)) fail(key);
        for (const [key, value] of Object.entries(req.query || {})) if (!Object.hasOwn(schema.query, key) || !schema.query[key](value)) fail(key);
        if (requestPath === "/users/account" && !body.password && !body.idToken) fail("account proof");
        next();
    } catch (error) { next(error); }
}
