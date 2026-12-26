import asyncio
import functools
import random
from typing import Callable, Any, Coroutine

import httpx
import openai

from utils.logging import get_logger

logger = get_logger(__name__)


def is_retryable(exc: Exception) -> bool:
    """Only transient failures: 429, 5xx, timeouts and dropped connections."""
    if getattr(exc, "code", None) == "insufficient_quota":
        return False
    if isinstance(exc, (openai.APIConnectionError, httpx.TransportError, TimeoutError, ConnectionError)):
        return True  # APITimeoutError is a subclass of APIConnectionError
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    return isinstance(status, int) and (status == 429 or status >= 500)


def async_retry(retries: int = 3, delay: float = 1.0):
    """
    Retry an async function on transient errors only, with exponential
    backoff and jitter. `retries` is the total number of attempts.
    """

    def decorator(func: Callable[..., Coroutine[Any, Any, Any]]):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(1, retries + 1):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    if attempt == retries or not is_retryable(e):
                        logger.error(f"{func.__name__} failed on attempt {attempt}/{retries}: {type(e).__name__}")
                        raise
                    wait = delay * 2 ** (attempt - 1) + random.uniform(0, delay)
                    logger.warning(f"{func.__name__} attempt {attempt}/{retries}: {type(e).__name__}. Retrying in {wait:.1f}s")
                    await asyncio.sleep(wait)

        return wrapper

    return decorator
