"""C6: daily meta-command quota per user and a global token budget. Days are IST."""
import asyncio
import os
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone

from cache.redis_client import redis
from utils.logging import get_logger

logger = get_logger(__name__)

META_COMMANDS = {"notes", "summarise", "key_concepts", "quiz", "study_plan"}
_TTL = 2 * 24 * 60 * 60
_IST = timezone(timedelta(hours=5, minutes=30))
_memory: dict[str, int] = {}
current_owner: ContextVar[str] = ContextVar("current_owner", default="")


def _key(name: str) -> str:
    return f"quota:{name}:{datetime.now(_IST):%Y-%m-%d}"


def _redis_add(key: str, amount: int) -> int:
    total = redis.incrby(key, amount)
    redis.expire(key, _TTL)
    return int(total)


async def _add(key: str, amount: int) -> int:
    try:
        return await asyncio.to_thread(_redis_add, key, amount)
    except Exception as exc:
        logger.warning("Usage counter falling back to memory: %s", type(exc).__name__)
        _memory[key] = _memory.get(key, 0) + amount
        return _memory[key]


async def take_meta(owner: str) -> bool:
    key = _key(f"meta:{owner}")
    if await _add(key, 1) <= int(os.getenv("META_PER_DAY", "25")):
        return True
    await _add(key, -1)
    return False


async def refund_meta(owner: str) -> None:
    await _add(_key(f"meta:{owner}"), -1)


async def budget_left() -> bool:
    return await _add(_key("tokens:global"), 0) < int(os.getenv("DAILY_TOKEN_BUDGET", "5000000"))


async def record_tokens(tokens: int) -> None:
    owner = current_owner.get()
    await _add(_key("tokens:global"), tokens)
    if owner:
        total = await _add(_key(f"tokens:{owner}"), tokens)
        logger.info("Token usage | owner=%s | tokens=%s | today=%s", owner[:12], tokens, total)
