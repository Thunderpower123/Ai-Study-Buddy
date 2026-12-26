import time
from groq import APIConnectionError, AsyncGroq, RateLimitError
from config.settings import settings
from utils.logging import get_logger

logger = get_logger(__name__)

client = AsyncGroq(api_key=settings.GROQ_API_KEY, timeout=12.0, max_retries=0)
_blocked_until = 0.0
_failures = 0  # consecutive timeouts, dropped connections and 5xx
FAILURE_LIMIT = 3
COOLDOWN_SECONDS = 60


def _open_breaker(reason: str) -> None:
    global _blocked_until, _failures
    _blocked_until = time.monotonic() + COOLDOWN_SECONDS
    _failures = 0
    logger.warning("Groq %s; skipping helper calls for %s seconds", reason, COOLDOWN_SECONDS)


async def groq_chat(messages):
    """Returns "" on any failure, so callers fall back to the raw question."""
    global _failures
    if time.monotonic() < _blocked_until:
        return ""
    model = settings.GROQ_MODEL
    effort = settings.GROQ_REASONING_EFFORT
    try:
        logger.info(f"Groq request | model={model}")
        res = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2,
            extra_body={"reasoning_effort": effort} if effort else None,
        )
        _failures = 0
        return (res.choices[0].message.content or "").strip()
    except RateLimitError:
        _open_breaker("rate limited")
        return ""
    except Exception as e:
        logger.error("Groq error | model=%s | type=%s", model, type(e).__name__)
        status = getattr(e, "status_code", None)
        if isinstance(e, APIConnectionError) or (isinstance(status, int) and status >= 500):
            _failures += 1
            if _failures >= FAILURE_LIMIT:
                _open_breaker("keeps failing")
        return ""
