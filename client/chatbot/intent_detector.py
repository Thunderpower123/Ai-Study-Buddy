"""
chatbot/intent_detector.py

Semantic intent detection using cosine similarity over OpenAI embeddings.
Replaces the keyword-matching approach in prompt_builder.py.

HOW IT WORKS
────────────
Each intent has a set of representative "seed phrases" — natural ways a
student might express that intent. On first use, all seed phrases are
embedded once and cached in memory (module-level dict). These cached
vectors never expire — they are static for the process lifetime.

At query time:
  1. Embed the user's question (1 API call, text-embedding-3-small)
  2. Compute cosine similarity against every seed phrase vector
  3. Average the top-2 scores per intent (reduces noise from outlier seeds)
  4. Pick the intent with the highest average score
  5. If that score >= SIMILARITY_THRESHOLD → return that intent
  6. If below threshold → fall back to keyword matching (safety net)
  7. If keyword matching also misses → return None (grounded mode)

WHY THIS IS BETTER THAN KEYWORD MATCHING
─────────────────────────────────────────
Old:  "can you summarize this for me"  → not in list → grounded (wrong)
New:  cosine similarity → summarise seeds ≈ 0.87 → summarise (correct)

Old:  "how does osmosis work" → hits "how does" → extended (false positive)
New:  no intent scores above threshold → None → grounded (correct)

THRESHOLD = 0.62
Lower → more detections (risk false positives)
Higher → fewer detections (risk false negatives, falls to grounded)
"""

import asyncio
from chatbot.task_intent import explicit_task, information_question, explicit_extension
import numpy as np
from typing import Optional, Dict, List, Tuple

from llm.openai_client import get_embedding
from cache.seed_store import load_vectors, save_vectors, seed_key
from config.settings import settings
from utils.logging import get_logger

logger = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# SIMILARITY THRESHOLD
# ─────────────────────────────────────────────────────────────────────────────
SIMILARITY_THRESHOLD = 0.62

# ─────────────────────────────────────────────────────────────────────────────
# SEED PHRASES PER INTENT
# ─────────────────────────────────────────────────────────────────────────────
INTENT_SEEDS: Dict[str, List[str]] = {
    "notes": [
        "give me detailed notes on this topic",
        "make notes from my uploaded documents",
        "create study notes for chapter 3",
        "write notes on this subject",
        "generate notes from these slides",
        "I need notes for this chapter",
        "notes on thermodynamics please",
        "prepare notes for me",
    ],
    "summarise": [
        "summarise my notes",
        "give me a summary of what I uploaded",
        "condense these notes into a summary",
        "can you summarize this for me",
        "what is the overall summary of my documents",
        "give me an overview of everything",
        "recap what my notes cover",
        "brief summary of the uploaded content",
    ],
    "key_concepts": [
        "what are the key concepts in my notes",
        "list the important concepts from these documents",
        "extract the main ideas from my notes",
        "what are the core topics covered",
        "important terms and definitions from my notes",
        "what are the main topics in these slides",
        "explain all the key concepts",
        "list everything important from my notes",
    ],
    "quiz": [
        "quiz me on this topic",
        "test my knowledge on chapter 3",
        "generate a quiz from my notes",
        "ask me questions about this",
        "create a test for me",
        "I want to practice questions on this",
        "give me MCQs on this topic",
        "examine me on what I uploaded",
    ],
    "study_plan": [
        "create a study plan from my notes",
        "help me plan how to study this",
        "make a schedule to cover all these topics",
        "how should I study this material",
        "study schedule for my uploaded notes",
        "plan my revision for this subject",
        "what order should I study these topics in",
        "help me organise my study sessions",
    ],
}

# ─────────────────────────────────────────────────────────────────────────────
# KEYWORD FALLBACK — safety net only, not primary detection.
# Only unambiguous phrases with zero false-positive risk.
# ─────────────────────────────────────────────────────────────────────────────
KEYWORD_FALLBACK: Dict[str, List[str]] = {
    "notes":        ["make notes", "give me notes", "create notes", "write notes", "notes on", "notes for"],
    "summarise":    ["summarise my notes", "summarize my notes", "give me a summary", "summary of my notes"],
    "key_concepts": ["key concepts", "main concepts", "important concepts", "main topics"],
    "quiz":         ["quiz me", "test me", "give me a quiz", "create a quiz", "practice questions"],
    "study_plan":   ["study plan", "study schedule", "help me study"],
}

# ─────────────────────────────────────────────────────────────────────────────
# EXTENDED MODE SEEDS
# Focused on "explain beyond my notes" — NOT general question starters.
# ─────────────────────────────────────────────────────────────────────────────
EXTENDED_SEEDS: List[str] = [
    "explain this in simpler terms",
    "I don't understand, can you simplify",
    "give me a real world example of this",
    "explain further beyond the notes",
    "tell me more than what is in my notes",
    "break this down in an easier way",
    "what does this mean in practice",
    "make this easier to understand",
]

# ─────────────────────────────────────────────────────────────────────────────
# MODULE-LEVEL CACHE
# _CACHE_READY is only set True if at least some seeds embedded successfully.
# If OpenAI is down at startup, _CACHE_READY stays False so the next request
# retries initialisation instead of silently using an empty cache forever.
# ─────────────────────────────────────────────────────────────────────────────
_INTENT_SEED_CACHE: Dict[str, List[List[float]]] = {}
_EXTENDED_SEED_CACHE: List[List[float]] = []
_CACHE_READY = False


def _cosine(a: List[float], b: List[float]) -> float:
    va, vb = np.array(a), np.array(b)
    norm_a, norm_b = np.linalg.norm(va), np.linalg.norm(vb)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(va, vb) / (norm_a * norm_b))


async def _init_cache() -> None:
    global _INTENT_SEED_CACHE, _EXTENDED_SEED_CACHE, _CACHE_READY

    if _CACHE_READY:
        return

    logger.info("Initialising intent seed vector cache...")

    all_intents = list(INTENT_SEEDS.keys())
    all_seed_lists = [INTENT_SEEDS[intent] for intent in all_intents]

    flat_seeds: List[str] = []
    intent_boundaries: List[Tuple[int, int]] = []

    for seed_list in all_seed_lists:
        start = len(flat_seeds)
        flat_seeds.extend(seed_list)
        intent_boundaries.append((start, len(flat_seeds)))

    ext_start = len(flat_seeds)
    flat_seeds.extend(EXTENDED_SEEDS)
    ext_end = len(flat_seeds)

    key = seed_key(settings.OPENAI_EMBEDDING_MODEL, flat_seeds)
    stored = await load_vectors(key, len(flat_seeds))
    all_vectors = stored or await asyncio.gather(
        *(get_embedding(seed) for seed in flat_seeds), return_exceptions=True
    )

    total_successful = 0

    for i, intent in enumerate(all_intents):
        start, end = intent_boundaries[i]
        intent_vectors = []
        for v in all_vectors[start:end]:
            if isinstance(v, Exception) or not v:
                logger.warning(f"Failed to embed seed for intent '{intent}': {v}")
                continue
            intent_vectors.append(v)
            total_successful += 1
        _INTENT_SEED_CACHE[intent] = intent_vectors

    _EXTENDED_SEED_CACHE = []
    for v in all_vectors[ext_start:ext_end]:
        if isinstance(v, Exception) or not v:
            continue
        _EXTENDED_SEED_CACHE.append(v)
        total_successful += 1

    if total_successful == 0:
        # All embeddings failed — do NOT mark cache as ready.
        # Next request will retry initialisation.
        logger.error(
            "Intent cache initialisation failed — all seed embeddings returned errors. "
            "Falling back to keyword detection. Will retry on next request."
        )
        return

    _CACHE_READY = True
    # Store only a complete set, so a partial failure is never shared
    if stored is None and total_successful == len(flat_seeds):
        await save_vectors(key, all_vectors)
    logger.info(
        f"Intent cache ready: {sum(len(v) for v in _INTENT_SEED_CACHE.values())} "
        f"seed vectors across {len(_INTENT_SEED_CACHE)} intents + "
        f"{len(_EXTENDED_SEED_CACHE)} extended seeds "
        f"({total_successful}/{len(flat_seeds)} seeds embedded successfully)"
    )


def _score_intent(query_vec: List[float], seed_vecs: List[List[float]]) -> float:
    """Average of top-2 cosine similarities between query and seeds."""
    if not seed_vecs:
        return 0.0
    scores = sorted(
        [_cosine(query_vec, sv) for sv in seed_vecs],
        reverse=True
    )
    top_n = min(2, len(scores))
    return sum(scores[:top_n]) / top_n


def _keyword_fallback(question: str) -> Optional[str]:
    if information_question(question):
        return None
    task = explicit_task(question)
    if task:
        return task
    q = question.lower().strip()
    for intent, keywords in KEYWORD_FALLBACK.items():
        for kw in keywords:
            if kw in q:
                logger.info(f"Keyword fallback matched intent='{intent}' via '{kw}'")
                return intent
    return None


async def detect_intent(question: str) -> Optional[str]:
    """
    Detects student intent using semantic similarity.
    Returns: "notes" | "summarise" | "key_concepts" | "quiz" | "study_plan" | None
    None → no special intent → grounded/extended mode.
    """
    task = explicit_task(question)
    if task:
        return task
    if information_question(question):
        return None
    try:
        await _init_cache()

        # If cache is still not ready (e.g. OpenAI was down), fall back to keywords
        if not _CACHE_READY:
            logger.warning("Cache not ready — using keyword fallback for intent detection")
            return _keyword_fallback(question)

        query_vec = await get_embedding(question)
        if not query_vec:
            logger.warning("Empty embedding for question — falling back to keywords")
            return _keyword_fallback(question)

        scores: Dict[str, float] = {}
        for intent, seed_vecs in _INTENT_SEED_CACHE.items():
            scores[intent] = _score_intent(query_vec, seed_vecs)

        score_str = " | ".join(f"{k}={v:.3f}" for k, v in sorted(scores.items(), key=lambda x: -x[1]))
        logger.info(f"Intent scores: {score_str}")

        best_intent = max(scores, key=scores.get)
        best_score = scores[best_intent]

        if best_score >= SIMILARITY_THRESHOLD:
            logger.info(f"Semantic intent detected: '{best_intent}' (score={best_score:.3f})")
            return best_intent

        logger.info(
            f"Best semantic score {best_score:.3f} below threshold {SIMILARITY_THRESHOLD} "
            f"— trying keyword fallback"
        )

        kw_result = _keyword_fallback(question)
        if kw_result:
            return kw_result

        logger.info("No intent detected → grounded mode")
        return None

    except Exception as e:
        logger.error(f"Intent detection failed: {e} — falling back to keywords")
        return _keyword_fallback(question)


async def detect_extended_mode_semantic(question: str) -> bool:
    """
    Returns True if the student wants explanation beyond their notes.
    Fixes false positive: "how does X work" no longer triggers extended mode.
    """
    if explicit_extension(question):
        return True
    try:
        await _init_cache()

        if not _CACHE_READY or not _EXTENDED_SEED_CACHE:
            return False

        query_vec = await get_embedding(question)
        if not query_vec:
            return False

        score = _score_intent(query_vec, _EXTENDED_SEED_CACHE)
        logger.info(f"Extended mode score: {score:.3f} (threshold={SIMILARITY_THRESHOLD})")
        return score >= SIMILARITY_THRESHOLD

    except Exception as e:
        logger.error(f"Extended mode detection failed: {e}")
        return False


def cache_ready() -> bool:
    return _CACHE_READY


async def warmup_intent_cache() -> None:
    """Pre-computes all seed embeddings on startup. Called from main.py."""
    await _init_cache()
    if _CACHE_READY:
        logger.info("Intent cache warmed up successfully.")
    else:
        logger.warning(
            "Intent cache warmup failed — semantic detection will not be available "
            "until OpenAI connectivity is restored. Keyword fallback is active."
        )
