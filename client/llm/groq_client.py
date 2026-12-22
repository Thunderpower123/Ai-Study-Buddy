import time
from groq import AsyncGroq, RateLimitError
from config.settings import settings
from utils.logging import get_logger

logger = get_logger(__name__)

client = AsyncGroq(api_key=settings.GROQ_API_KEY, timeout=12.0, max_retries=0)
_blocked_until = 0.0


async def groq_chat(messages):
    global _blocked_until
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
        return (res.choices[0].message.content or "").strip()
    except RateLimitError:
        _blocked_until = time.monotonic() + 60
        logger.warning("Groq rate limited; skipping helper calls for 60 seconds")
        return ""
    except Exception as e:
        logger.error("Groq error | model=%s | type=%s", model, type(e).__name__)
        return ""
