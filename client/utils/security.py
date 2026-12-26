"""Security headers for the internal JSON API."""

class SecurityHeadersMiddleware:
    def __init__(self, app, production=False):
        self.app = app
        self.headers = {
            b"x-content-type-options": b"nosniff",
            b"x-frame-options": b"DENY",
            b"referrer-policy": b"no-referrer",
            b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
        }
        if production:
            self.headers[b"strict-transport-security"] = b"max-age=31536000"
            self.headers[b"content-security-policy"] = b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'"

    async def __call__(self, scope, receive, send):
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in self.headers]
                message = {**message, "headers": headers + list(self.headers.items())}
            await send(message)
        await self.app(scope, receive, send_with_headers)
