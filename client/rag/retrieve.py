import os
from typing import Tuple, List, Dict, Optional

from llm.openai_client import get_embedding
from rag.vector_store import search_vectors
from rag.mmr import mmr_select

from chatbot.query_rewriter import rewrite_query
from chatbot.query_expander import expand_query
from chatbot.prompt_builder import detect_meta_command, detect_detail_mode, is_document_overview

from utils.logging import get_logger
from utils.errors import DependencyError

logger = get_logger(__name__)

# F28: threshold for normal questions, chosen from data. 0.41 was picked on the calibration half of the gold
# set (per-variant score, eval/calibrate.py); report-half recall went 0.391 -> 0.609 vs the old 0.5.
# RETRIEVAL_SCORE_THRESHOLD still overrides it for experiments.
NORMAL_SCORE_THRESHOLD = float(os.getenv("RETRIEVAL_SCORE_THRESHOLD", "0.41"))

# F28: confidence cutoffs on the average cosine between the question vector and the selected chunks.
# medium 0.434 maximised Youden's J on the calibration half; on the report half medium answers were good 9/9
# and low ones 4/7. No cutoff reached 90% good with >= 5 questions behind it, so "high" is NOT calibrated: it
# keeps the old 0.8, which none of the 38 normal questions reached, so the app emits only medium and low.
CONFIDENCE_MEDIUM = 0.434
CONFIDENCE_HIGH = 0.8


def confidence_label(avg_relevance: float) -> str:
    if avg_relevance >= CONFIDENCE_HIGH:
        return "high"
    if avg_relevance >= CONFIDENCE_MEDIUM:
        return "medium"
    return "low"


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: expand meta-command into broad sweeping queries — unchanged from v1
# ─────────────────────────────────────────────────────────────────────────────

def _expand_meta_query(meta: str, question: str) -> List[str]:
    """
    For meta-commands, use hand-crafted broad queries instead of Groq expansion.
    These sweep wide across the document rather than targeting a specific topic.
    """
    base = [question]

    if meta == "summarise":
        return base + [
            "main topics overview introduction",
            "key points definitions concepts explained",
            "conclusion summary findings results",
        ]
    elif meta == "key_concepts":
        return base + [
            "definition concept theory principle",
            "important terms vocabulary explained",
            "formula equation method process steps",
        ]
    elif meta == "quiz":
        return base + [
            "main concepts definitions key facts",
            "important points questions answers topics",
            "examples applications problems solutions",
        ]
    elif meta == "study_plan":
        return base + [
            "topics covered chapters sections",
            "concepts difficulty complexity breakdown",
            "definitions examples applications",
        ]
    elif meta == "notes":
        return base + [
            "main topics key concepts definitions",
            "important points explained with examples",
            "formulas methods procedures steps",
        ]
    else:
        return base


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: retrieval config based on pre-resolved meta and detail flags
# ─────────────────────────────────────────────────────────────────────────────

def _get_retrieval_config(meta: Optional[str], is_detail: bool) -> Dict:
    """
    Returns top_k, mmr_top_k, and score_threshold based on query type.

    | Query type         | top_k | mmr_top_k | score_threshold |
    |--------------------|-------|-----------|-----------------|
    | Normal question    |   8   |     5     |      0.41       |
    | Detail / elaborate |  15   |    10     |      0.3        |
    | Meta-command       |  20   |    15     |      0.0        |
    """
    if meta is not None:
        return {"top_k": 20, "mmr_top_k": 15, "score_threshold": 0.0}
    elif is_detail:
        return {"top_k": 15, "mmr_top_k": 10, "score_threshold": 0.3}
    else:
        return {"top_k": 8, "mmr_top_k": 5, "score_threshold": NORMAL_SCORE_THRESHOLD}


# ─────────────────────────────────────────────────────────────────────────────
# MAIN: retrieve_chunks
# Returns (context, sources, confidence, meta)
# meta is returned so chat_service.py doesn't need to call detect_meta_command
# again — avoids a redundant embedding API call per request.
# ─────────────────────────────────────────────────────────────────────────────

async def retrieve_chunks(
    question: str,
    session_id: str,
    chat_history: List[Dict] = None,
    owner: str | None = None,
) -> Tuple[str, List[Dict], str, Optional[str]]:
    """
    Full retrieval pipeline.
    Returns (context_string, sources, confidence, meta).

    meta is the resolved intent ("notes" | "summarise" | ... | None).
    Returned so the caller (chat_service) can reuse it without a second
    detect_meta_command call and a second embedding API call.
    """
    try:
        # Step 0: Detect intent once — result passed to config + expansion
        # A broad request such as "what is this PDF about?" contains no useful
        # subject term. Sweep the session like a summary request instead of
        # applying the calibrated threshold for specific questions.
        meta = "summarise" if is_document_overview(question) else await detect_meta_command(question)
        is_detail = detect_detail_mode(question)

        config = _get_retrieval_config(meta, is_detail)
        top_k = config["top_k"]
        mmr_top_k = config["mmr_top_k"]
        score_threshold = config["score_threshold"]

        logger.info(
            f"Retrieval config | top_k={top_k} mmr_top_k={mmr_top_k} "
            f"score_threshold={score_threshold} | meta={meta} detail={is_detail}"
        )

        # Step 1: Query rewrite
        if meta is None:
            rewritten_question = await rewrite_query(question, chat_history or [])
            logger.info(f"Rewritten query: {rewritten_question}")
        else:
            rewritten_question = question
            logger.info(f"Meta-command ({meta}) — skipping query rewrite")

        # Step 2: Query expansion
        if meta is not None:
            queries = _expand_meta_query(meta, rewritten_question)
            logger.info(f"Meta query expansion ({len(queries)} variants): {queries}")
        else:
            queries = await expand_query(rewritten_question)
            logger.info(f"Groq expanded queries ({len(queries)} variants): {queries}")

        # Step 3: Embed + search each query variant
        all_results = []
        # F15: variant text -> vector, kept so Step 5 (MMR) does not embed the
        # rewritten question a second time.
        query_vectors: Dict[str, list] = {}
        for q in queries:
            logger.info(f"Embedding + searching: '{q[:60]}'")
            query_vector = await get_embedding(q)
            query_vectors[q] = query_vector
            if not query_vector:
                logger.warning(f"Empty embedding returned for query variant: '{q[:60]}'")
                continue

            search_args = {"owner": owner} if owner else {}
            results = await search_vectors(
                session_id, query_vector, top_k=top_k,
                score_threshold=score_threshold, **search_args
            )
            logger.info(f"  → {len(results)} results")
            all_results.extend(results)

        if not all_results:
            logger.info("No relevant chunks found after all query variants.")
            return "", [], "low", meta

        # Step 4: Deduplicate by text content
        unique_texts = set()
        deduped = []
        for r in all_results:
            text = r.get("text", "")
            if text and text not in unique_texts:
                unique_texts.add(text)
                deduped.append(r)

        logger.info(f"After dedup: {len(deduped)} unique chunks from {len(all_results)} total")

        # Step 5: MMR selection
        # F15: the rewritten question is queries[0] in both paths (normal and
        # meta), so its vector is already computed. Only embed if the expander
        # did not return it.
        # F24: this ONE vector (the user's question, rewritten to stand alone) is
        # the reference for MMR relevance and for the confidence label below.
        if rewritten_question in query_vectors:
            query_vector = query_vectors[rewritten_question]
        else:
            query_vector = await get_embedding(rewritten_question)
        mmr_candidates = [r for r in deduped if r.get("vector")]

        relevance_from_question_vector = True
        if not query_vector or not mmr_candidates:
            selected = sorted(deduped, key=lambda r: r.get("score", 0), reverse=True)[:mmr_top_k]
            relevance_from_question_vector = False
            logger.warning(
                f"MMR skipped (no vectors) — using top-{mmr_top_k} by stored score; "
                f"confidence falls back to stored scores"
            )
        else:
            selected = mmr_select(query_vector, mmr_candidates, top_k=mmr_top_k)
            logger.info(f"MMR selected {len(selected)} diverse chunks")

        # Step 6: Build context string
        context_chunks = [r.get("text", "").strip() for r in selected if r.get("text")]
        context = "\n\n---\n\n".join(context_chunks)

        # Step 7: Build sources list
        sources = [
            {
                "sourceKey": r.get("sourceKey", ""),
                "filename": r.get("filename", ""),  # Legacy index only; new writes omit names.
                "section": f"Chunk {r.get('chunk_index', -1)}"
            }
            for r in selected
        ]

        # Step 8: Confidence from average similarity to the question vector (F24).
        # Same numbers MMR used as relevance. Cutoffs: CONFIDENCE_MEDIUM / CONFIDENCE_HIGH (F28).
        if relevance_from_question_vector:
            scores = [r["relevance"] for r in selected]
        else:
            scores = [r.get("score", 0) for r in selected]
        avg_score = sum(scores) / len(scores) if scores else 0

        confidence = confidence_label(avg_score)

        logger.info(
            f"Retrieval complete | selected={len(selected)} chunks | "
            f"avg_relevance={avg_score:.3f} | confidence={confidence}"
        )

        return context, sources, confidence, meta

    except Exception as e:
        logger.error(f"Error during retrieval: {e}")
        # F3: a failed dependency must not look like "no matches".
        if isinstance(e, DependencyError):
            raise
        raise DependencyError("Retrieval failed") from e
