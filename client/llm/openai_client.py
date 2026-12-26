from openai import AsyncOpenAI
from typing import List, Dict

from config.settings import settings
from cache.usage_limits import record_tokens
from utils.logging import get_logger
from utils.retry import async_retry

logger = get_logger(__name__)

# Chat and query calls: our decorator is the only retry layer (C7)
client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY, max_retries=0, timeout=40.0)
# Ingest work (summaries, vision) is not behind a user request timeout
background_client = client.with_options(max_retries=2, timeout=90.0)

# Modes that generate long structured output — quiz, summary, detailed notes, study plan, etc.
# These need a much higher token ceiling or GPT cuts off mid-response.
LONG_OUTPUT_MODES = {"quiz", "summarise", "key_concepts", "study_plan", "detail", "notes"}


def _clean_text(text: str) -> str:
    """
    Basic text cleaning before sending to embedding model.
    """
    if not text:
        return ""
    return " ".join(text.strip().split())


@async_retry(retries=3, delay=1.0)
async def get_embedding(text: str) -> List[float]:
    """
    Generates an embedding vector for the given text.
    Model: settings.OPENAI_EMBEDDING_MODEL
    """
    try:
        cleaned = _clean_text(text)
        if not cleaned:
            logger.warning("Empty text received for embedding.")
            return []

        response = await client.embeddings.create(
            model=settings.OPENAI_EMBEDDING_MODEL,
            input=cleaned,
            timeout=15.0
        )
        embedding = response.data[0].embedding
        logger.info(f"Embedding generated | model={settings.OPENAI_EMBEDDING_MODEL}")
        return embedding

    except Exception as e:
        logger.error(f"Error generating embedding: {e}")
        raise


@async_retry(retries=3, delay=1.0)
async def get_embeddings_batch(texts: List[str]) -> List[List[float]]:
    """
    Generates embeddings for a list of texts in a single API call.
    OpenAI supports up to 2048 inputs per request.
    """
    try:
        if not texts:
            logger.warning("Empty texts list passed to batch embedding.")
            return []

        cleaned = [_clean_text(t) for t in texts]
        indexed = [(i, t) for i, t in enumerate(cleaned) if t]

        if not indexed:
            logger.warning("All texts were empty after cleaning.")
            return [[] for _ in texts]

        indices, valid_texts = zip(*indexed)

        response = await client.embeddings.create(
            model=settings.OPENAI_EMBEDDING_MODEL,
            input=list(valid_texts),
            timeout=15.0
        )

        result: List[List[float]] = [[] for _ in texts]
        for rank, original_idx in enumerate(indices):
            result[original_idx] = response.data[rank].embedding

        logger.info(f"Batch embedding complete: {len(valid_texts)}/{len(texts)} texts embedded | model={settings.OPENAI_EMBEDDING_MODEL}")
        return result

    except Exception as e:
        logger.error(f"Error generating batch embeddings: {e}")
        raise


@async_retry(retries=2, delay=1.0)
async def get_chat_response(messages: List[Dict], mode: str = "grounded") -> str:
    """
    Generates a chat completion from OpenAI.
    Model: settings.OPENAI_CHAT_MODEL

    max_tokens scales with mode:
    - Long output modes (quiz, summarise, notes, study plan): 4000 tokens
    - Normal grounded/extended: 1500 tokens

    This prevents GPT from cutting off a quiz mid-question or
    truncating a detailed explanation.
    """
    try:
        if not messages:
            logger.warning("Empty messages list passed to chat.")
            return ""

        # Scale token limit based on what GPT needs to produce
        max_tokens = 4000 if mode in LONG_OUTPUT_MODES else 1500

        logger.info(f"Chat request | model={settings.OPENAI_CHAT_MODEL} | mode={mode} | max_tokens={max_tokens}")

        request_messages = list(messages)
        if mode == "summarise":
            request_messages.insert(0, {"role": "system", "content":
                "Keep the entire summary under 900 words. Cover every major section briefly, "
                "including the final sections. Use complete sentences and retain numbered citations."})
        for attempt in range(2):
            response = await client.chat.completions.create(
                model=settings.OPENAI_CHAT_MODEL,
                messages=request_messages,
                max_completion_tokens=max_tokens,
                reasoning_effort="none",
                temperature=0.3
            )
            used = getattr(getattr(response, "usage", None), "total_tokens", None)
            if isinstance(used, int):
                await record_tokens(used)  # Count both drafts, including discarded truncated output.
            choice = response.choices[0]
            if choice.finish_reason != "length":
                break
            if attempt or mode not in LONG_OUTPUT_MODES:
                raise ValueError("Model response exceeded its output limit; incomplete answer discarded")
            request_messages.insert(0, {"role": "system", "content":
                "The previous draft exceeded its output limit. Rewrite the complete requested answer "
                "in under 450 words. Include every requested part briefly; keep citations and finish every sentence."})
        reply = (choice.message.content or "").strip()
        logger.info("Chat response generated successfully.")
        return reply

    except Exception as e:
        logger.error(f"Error generating chat response: {e}")
        raise
