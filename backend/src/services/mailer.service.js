// Resend over plain HTTPS, so no extra dependency. Tests replace mailer.send.
export const mailer = {
    async send({ to, subject, text }) {
        const key = process.env.RESEND_API_KEY;
        if (!key) throw new Error("RESEND_API_KEY is not set");
        const response = await fetch("https://api.resend.com/emails", {
            method: "POST",
            headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
            body: JSON.stringify({ from: process.env.MAIL_FROM || "AcadAI <onboarding@resend.dev>", to, subject, text }),
            signal: AbortSignal.timeout(10_000),
        });
        if (!response.ok) throw new Error(`Email provider returned ${response.status}`);
    },
};
