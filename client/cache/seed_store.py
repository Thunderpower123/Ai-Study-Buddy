"""C8: intent seed vectors shared through Redis, so a new process skips embedding them."""
import asyncio
import base64
import hashlib
import json

import numpy as np

from cache.redis_client import redis
from utils.logging import get_logger

logger = get_logger(__name__)


def seed_key(model: str, seeds: list[str]) -> str:
    digest = hashlib.sha256(json.dumps([model, seeds]).encode()).hexdigest()
    return f"intent:seeds:{digest}"


async def load_vectors(key: str, count: int) -> list[list[float]] | None:
    try:
        raw = await asyncio.to_thread(redis.get, key)
        if not raw:
            return None
        flat = np.frombuffer(base64.b64decode(raw), dtype=np.float32)
        return flat.reshape(count, -1).tolist()
    except Exception as exc:
        logger.warning("Seed cache read failed: %s", type(exc).__name__)
        return None


async def save_vectors(key: str, vectors: list[list[float]]) -> None:
    try:
        # float32 + base64 keeps the value well under Upstash's request size limit
        packed = base64.b64encode(np.asarray(vectors, dtype=np.float32).tobytes()).decode()
        await asyncio.to_thread(redis.set, key, packed)
    except Exception as exc:
        logger.warning("Seed cache write failed: %s", type(exc).__name__)
