import asyncio
import hashlib
from collections import OrderedDict
from typing import List, Optional
from config.settings import settings
from utils.logging import get_logger
from llm.openai_client import get_embeddings_batch

logger = get_logger(__name__)

# OpenAI supports up to 2048 inputs per batch call but has a 300,000 token
# per request limit. The 8051 Mazidi book chunks average ~660 tokens each,
# so 50 chunks per batch stays safely under the limit (50 × 660 = ~33,000).
BATCH_SIZE = 50
MAX_CONCURRENT_BATCHES = 3
MAX_CACHED_EMBEDDINGS = 4096
_cache: OrderedDict[str, List[float]] = OrderedDict()


def clear_embedding_cache() -> None:
    _cache.clear()


def _key(text: str) -> str:
    normalized = " ".join(text.strip().split())
    return hashlib.sha256((settings.OPENAI_EMBEDDING_MODEL + "\0" + normalized).encode()).hexdigest()


async def embed_chunks(chunks: List[str]) -> List[Optional[List[float]]]:
    """
    Generates embeddings for a list of text chunks using batch API calls.

    - Sends chunks in batches of BATCH_SIZE (50)
    - One API call per batch instead of one per chunk (major speed win)
    - Returns a list ALIGNED to the input: result[i] is the vector for
      chunks[i], or None if that chunk's embedding came back empty (F1).
      Callers must filter (chunk, vector) pairs together, never one list alone.

    Example: 455 chunks → 10 API calls instead of 455.
    """
    vectors: List[Optional[List[float]]] = [None] * len(chunks)
    missing: dict[str, tuple[str, list[int]]] = {}
    for i, chunk in enumerate(chunks):
        if not chunk.strip():
            continue
        key = _key(chunk)
        if key in _cache:
            _cache.move_to_end(key)
            vectors[i] = _cache[key]
        elif key in missing:
            missing[key][1].append(i)
        else:
            missing[key] = (chunk, [i])

    entries = list(missing.items())
    batches = [entries[i:i + BATCH_SIZE] for i in range(0, len(entries), BATCH_SIZE)]
    limit = asyncio.Semaphore(MAX_CONCURRENT_BATCHES)

    async def run_batch(batch):
        async with limit:
            result = await get_embeddings_batch([item[1][0] for item in batch])
        if len(result) != len(batch):
            raise ValueError(f"Embedding count mismatch: got {len(result)} for {len(batch)} chunks")
        return list(zip(batch, result))

    completed = await asyncio.gather(*(run_batch(batch) for batch in batches))
    for batch in completed:
        for ((key, (_, positions)), vector) in batch:
            if not vector:
                continue
            for i in positions:
                vectors[i] = vector
            _cache[key] = vector
            _cache.move_to_end(key)
            if len(_cache) > MAX_CACHED_EMBEDDINGS:
                _cache.popitem(last=False)

    logger.info("Embedding complete: %s/%s chunks embedded, %s unique API inputs",
                sum(bool(vector) for vector in vectors), len(chunks), len(entries))
    return vectors
