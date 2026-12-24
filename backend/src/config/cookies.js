import jwt from "jsonwebtoken";

// F10: flags come from the environment so deployment only changes settings.
export function cookieOptions(env = process.env) {
    const sameSite = (env.COOKIE_SAMESITE || "lax").toLowerCase();
    if (!["lax", "strict", "none"].includes(sameSite)) throw new Error("COOKIE_SAMESITE must be lax, strict or none");
    const secure = env.COOKIE_SECURE ? env.COOKIE_SECURE === "true" : env.NODE_ENV === "production";
    if (sameSite === "none" && !secure) throw new Error("COOKIE_SAMESITE=none needs COOKIE_SECURE=true");
    return { httpOnly: true, secure, sameSite };
}

// The cookie expires together with the token it carries
export const tokenCookieOptions = (token) =>
    ({ ...cookieOptions(), maxAge: Math.max(jwt.decode(token).exp * 1000 - Date.now(), 0) });
