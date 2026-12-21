// Fail fast: refuse to start when a required setting is missing or blank.
export const REQUIRED_ENV = [
    "MONGODB_URI",
    "ACCESS_TOKEN_SECRET",
    "ACCESS_TOKEN_EXPIRY",
    "REFRESH_TOKEN_SECRET",
    "REFRESH_TOKEN_EXPIRY",
    "SERVICE_KEY",
    "OWNER_TOKEN_SECRET",
    "PYTHON_CLIENT_URL",
    "GOOGLE_CLIENT_ID",
];

export const assertEnv = (env = process.env) => {
    const missing = REQUIRED_ENV.filter((key) => !env[key]?.trim());
    if (missing.length) {
        throw new Error(
            `Missing or blank required settings: ${missing.join(", ")}. ` +
            "Set them in backend/.env (see backend/.env.example)."
        );
    }
    if (Buffer.byteLength(env.OWNER_TOKEN_SECRET, "utf8") < 32) {
        throw new Error("OWNER_TOKEN_SECRET must be at least 32 bytes.");
    }
};
