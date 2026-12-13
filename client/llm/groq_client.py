from groq import AsyncGroq
from config.settings import settings
from utils.logging import get_logger

logger = get_logger(__name__)

client = AsyncGroq(api_key=settings.GROQ_API_KEY)


async def groq_chat(messages):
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
    except Exception as e:
        logger.error(f"Groq error | model={model}: {e}")
        return ""