from typing import List, Optional
from utils.logging import get_logger
from llm.openai_client import get_embeddings_batch

logger = get_logger(__name__)

# OpenAI supports up to 2048 inputs per batch call but has a 300,000 token
# per request limit. The 8051 Mazidi book chunks average ~660 tokens each,
# so 50 chunks per batch stays safely under the limit (50 × 660 = ~33,000).
BATCH_SIZE = 50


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
    vectors: List[Optional[List[float]]] = []
    total = len(chunks)
    empty = 0

    for batch_start in range(0, total, BATCH_SIZE):
        batch = chunks[batch_start: batch_start + BATCH_SIZE]
        batch_end = batch_start + len(batch)

        logger.info(f"Embedding batch {batch_start + 1}–{batch_end} of {total} chunks...")

        try:
            batch_vectors = await get_embeddings_batch(batch)

            if len(batch_vectors) != len(batch):
                raise ValueError(
                    f"Embedding count mismatch: got {len(batch_vectors)} for {len(batch)} chunks"
                )

            for i, vec in enumerate(batch_vectors):
                if not vec:
                    logger.warning(f"Empty embedding for chunk {batch_start + i + 1}, marking None.")
                    empty += 1
                    vectors.append(None)
                else:
                    vectors.append(vec)

        except Exception as e:
            logger.error(f"Failed to embed batch {batch_start + 1}–{batch_end}: {e}")
            raise  # Let retry / upstream handle

    logger.info(f"Embedding complete: {total - empty}/{total} chunks embedded, {empty} empty.")
    return vectors
