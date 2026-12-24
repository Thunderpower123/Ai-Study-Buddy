import asyncio
import json
from typing import Dict, List, Optional

from upstash_redis import Redis

from config.settings import settings
from utils.logging import get_logger

logger = get_logger(__name__)

# Single shared Redis client (Upstash REST-based)
redis = Redis(
    url=settings.UPSTASH_REDIS_REST_URL,
    token=settings.UPSTASH_REDIS_REST_TOKEN
)

# F7: history is a Redis LIST, one JSON message per element.
MAX_HISTORY_MESSAGES = 20      # the prompt uses the last 6; the rest is headroom for the rewriter
HISTORY_TTL_SECONDS = 3600


def _build_key(session_id: str) -> str:
    """
    Redis key for a session's chat history (a list).

    The suffix is ":history", not ":messages": before F7 that key held one JSON string.
    A new name means leftover old keys are never read as lists; they just expire.
    """
    return f"session:{session_id}:history"


async def get_chat_history(session_id: str) -> List[Dict]:
    """
    Returns the stored messages, oldest first: [{"role": "user", "content": "..."}, ...]

    - Missing key, Redis failure or unreadable entries never raise: the result is [] (or
      the readable entries). Node sends its own history to rehydrate an expired cache.
    """
    try:
        key = _build_key(session_id)
        raw_items = await asyncio.to_thread(redis.lrange, key, 0, -1)

        messages = []
        for raw in raw_items or []:
            try:
                if isinstance(raw, (bytes, bytearray)):
                    raw = raw.decode("utf-8")
                item = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                logger.warning(f"Skipping unreadable history entry for key={key}")
                continue
            if isinstance(item, dict) and "role" in item and "content" in item:
                messages.append(item)
        return messages

    except Exception as e:
        logger.error(f"Error fetching chat history for session={session_id}: {e}")
        return []


async def delete_chat_history(session_id: str) -> None:
    """Removes a session's cached chat. A failure is only logged: the key expires within the TTL."""
    try:
        await asyncio.to_thread(redis.delete, _build_key(session_id))
    except Exception as e:
        logger.error(f"Error deleting chat history for session={session_id}: {e}")


async def append_chat_turn(
    session_id: str,
    question: str,
    answer: str,
    seed: Optional[List[Dict]] = None,
) -> None:
    """
    Appends one question/answer pair, keeps only the last MAX_HISTORY_MESSAGES, refreshes the TTL.

    Why a list push instead of read-modify-write of one blob: two quick messages can no longer
    overwrite each other (each push is atomic and the pair goes in as one command), the list
    cannot grow without bound, and nothing is re-serialised on every turn.

    `seed` is the history Node supplied after the cache expired; it is stored in front of the
    new turn so the next message finds the full recent context in Redis again.
    """
    try:
        key = _build_key(session_id)
        entries = [json.dumps({"role": m["role"], "content": m["content"]}) for m in (seed or [])]
        entries.append(json.dumps({"role": "user", "content": question}))
        entries.append(json.dumps({"role": "assistant", "content": answer}))

        pipe = redis.pipeline()
        pipe.rpush(key, *entries)
        pipe.ltrim(key, -MAX_HISTORY_MESSAGES, -1)
        pipe.expire(key, HISTORY_TTL_SECONDS)
        await asyncio.to_thread(pipe.exec)

        logger.info(f"Chat turn appended for session={session_id} (keep last {MAX_HISTORY_MESSAGES}, TTL={HISTORY_TTL_SECONDS}s)")

    except Exception as e:
        logger.error(f"Error saving chat history for session={session_id}: {e}")
        # Do not raise — caching failure should not break main flow
