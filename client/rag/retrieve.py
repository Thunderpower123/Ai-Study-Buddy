import asyncio
import os
import re
import tiktoken
from typing import Tuple, List, Dict, Optional

from llm.openai_client import get_embedding
from rag.vector_store import search_vectors
from rag.mmr import mmr_select
from rag.scope import chapter_from_question
from rag.long_context import choose_scope_rows, fetch_scope_rows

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
# medium 0.434 maximised Youden's J on the calibration half. No high cutoff reached the
# predeclared 90% good rate with at least 5 questions, so no high label is emitted.
CONFIDENCE_MEDIUM = 0.434

# Upper bound on neighbor text added to one answer's context.
NEIGHBOR_TOKEN_BUDGET = 1200

# Fact questions drop passages this far below the best relevance (chosen on the calibration half).
RELEVANCE_MARGIN = 0.10
MIN_PASSAGES = 2

def minimum_passages(question, history):
    return MIN_PASSAGES if history or re.search(r"\b(?:and|while|both|compare)\b", question, re.I) else 1


def source_section(row: Dict) -> str:
    """Human-readable location from indexed page/slide metadata."""
    path = row.get("sectionPath") or ""
    if re.fullmatch(r"Slide [0-9]+", path):
        return path
    start, end = row.get("pageStart"), row.get("pageEnd")
    if start is not None:
        return f"Pages {start}–{end}" if end is not None and end != start else f"Page {start}"
    return path or "Document"


async def expand_adjacent_formula_chunks(session_id: str, selected: List[Dict], owner: str | None,
                                         already: List[Dict] | None = None) -> List[Dict]:
    """Include nearby same-page elements around selected formula evidence."""
    from rag.vector_store import index
    ids = []
    for row in selected:
        key, number = row.get("sourceKey"), row.get("chunk_index")
        if key and isinstance(number, int) and number >= 0:
            ids.extend(f"{key}-chunk-{number + offset}" for offset in (-2, -1, 1, 2) if number + offset >= 0)
    if not ids:
        return selected
    try:
        response = await asyncio.to_thread(index.fetch, ids=list(dict.fromkeys(ids)), namespace=session_id)
    except Exception as exc:
        logger.warning("Formula neighbor fetch failed: %s", type(exc).__name__)
        return selected
    # `already` is the whole selection, so a passage cited elsewhere is not attached again.
    seen = {(row.get("sourceKey"), row.get("chunk_index")) for row in (already or selected)}
    encoding = tiktoken.get_encoding("cl100k_base")
    remaining = NEIGHBOR_TOKEN_BUDGET
    for parent in selected:
        key, number = parent.get("sourceKey"), parent.get("chunk_index")
        if not key or not isinstance(number, int):
            continue
        nearby = []
        for offset in (-2, -1, 1, 2):
            if number + offset < 0:
                continue
            vector = response.vectors.get(f"{key}-chunk-{number + offset}")
            metadata = (vector.metadata or {}) if vector else {}
            identity = (metadata.get("sourceKey"), metadata.get("chunk_index"))
            if not metadata.get("text") or identity in seen or identity[0] != key:
                continue
            if metadata.get("chunkType") == "summary":  # generated text must not be cited as the source
                continue
            if owner and metadata.get("owner") != owner:
                continue
            if metadata.get("pageStart") != parent.get("pageStart"):
                continue
            if metadata.get("sectionPath") != parent.get("sectionPath"):
                continue
            body = metadata["text"].split("\n\n", 1)[-1]
            cost = len(encoding.encode(body))
            if cost > remaining:
                continue
            remaining -= cost
            nearby.append(body)
            parent.setdefault("neighbors", []).append(dict(metadata))
            seen.add(identity)
        if nearby:
            parent.setdefault("base_text", parent["text"])
            parent["text"] = "\n\n".join([parent["text"], *nearby])
    return selected


def preserve_meta_coverage(meta: str | None, selected: List[Dict],
                           first_query_rows: List[Dict], limit: int) -> List[Dict]:
    """Keep topical notes comprehensive and retain the strongest summary evidence."""
    if meta == "notes" and first_query_rows:
        return first_query_rows[:20]
    if meta == "summarise" and first_query_rows:
        merged = []
        seen = set()
        for row in [*first_query_rows[:4], *selected]:
            identity = (row.get("sourceKey"), row.get("chunk_index"))
            if identity not in seen:
                seen.add(identity)
                merged.append(row)
        return merged[:limit]
    return selected


def is_formula_context_question(question: str) -> bool:
    return bool(re.search(r"\b(formula|expression|magnitude|load angle|step angle)\b", question.lower()))


def confidence_label(avg_relevance: float) -> str:
    if avg_relevance >= CONFIDENCE_MEDIUM:
        return "medium"
    return "low"


_ANCHOR_STOPWORDS = {
    "what", "which", "where", "when", "how", "does", "the", "for", "from", "with",
    "this", "that", "have", "are", "was", "were", "and", "into", "about", "according",
    "listed", "expression", "give", "tell", "notes", "file", "document", "value",
}


def _exact_term_candidates(question: str, rows: List[Dict]) -> List[Dict]:
    """Select only low-score chunks with a precise quoted/code anchor and a matching phrase."""
    words = re.findall(r"[a-z0-9]+", question.lower())
    terms = list(dict.fromkeys(w for w in words if w not in _ANCHOR_STOPWORDS and len(w) >= 2))
    quoted = [phrase.lower() for phrase in re.findall(r"['\"]([^'\"]{2,})['\"]", question)]
    codes = [word for word in terms if len(word) == 2 and word.isalpha()]
    if len(terms) < 2 or not (quoted or codes):
        return []
    pairs = [f"{a} {b}" for a, b in zip(terms, terms[1:]) if len(a) >= 3 and len(b) >= 3]
    accepted = []
    for row in rows:
        text = row.get("text", "").lower()
        normalized = " ".join(re.findall(r"[a-z0-9]+", text))
        present = sum(bool(re.search(rf"\b{re.escape(term)}\b", normalized)) for term in terms)
        precise = any(phrase in normalized for phrase in quoted) or any(
            re.search(rf"\b{re.escape(code)}\b", normalized) for code in codes)
        if precise and present >= 2 and present / len(terms) >= 0.6 and any(
            phrase in normalized for phrase in pairs
        ):
            accepted.append(row)
    return accepted[:3]


def _acronyms(question: str) -> List[str]:
    if question.isupper() and len(question.split()) > 1:
        return []
    return [w for w in dict.fromkeys(re.findall(r"\b[A-Z]{3,6}\b", question))
            if w not in {"PDF", "PPT", "PPTX", "DOCX", "TXT"}]


def _has_exact_anchor(question: str) -> bool:
    words = re.findall(r"[a-z0-9]+", question.lower())
    terms = [word for word in words if word not in _ANCHOR_STOPWORDS and len(word) >= 2]
    return len(terms) >= 2 and (bool(re.search(r"['\"][^'\"]{2,}['\"]", question)) or
                                any(len(word) == 2 and word.isalpha() for word in terms))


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
    source_keys: List[str] | None = None,
    chapter_key: str | None = None,
    trace: dict | None = None,
) -> Tuple[str, List[Dict], str, Optional[str]]:
    """
    Full retrieval pipeline.
    Returns (context_string, sources, confidence, meta).

    meta is the resolved intent ("notes" | "summarise" | ... | None).
    Returned so the caller (chat_service) can reuse it without a second
    detect_meta_command call and a second embedding API call.
    """
    try:
        chapter_key = chapter_key or chapter_from_question(question)
        # Step 0: Detect intent once — result passed to config + expansion
        # A broad request such as "what is this PDF about?" contains no useful
        # subject term. Sweep the session like a summary request instead of
        # applying the calibrated threshold for specific questions.
        meta = "summarise" if is_document_overview(question) else await detect_meta_command(question)
        is_detail = detect_detail_mode(question)

        # C23: a selected file/chapter can be read in full for broad tasks.
        # Larger scopes use all section summaries rather than 15 arbitrary hits.
        if meta is not None and (source_keys or chapter_key):
            scoped_rows = await fetch_scope_rows(session_id, source_keys, owner, chapter_key)
            chosen = choose_scope_rows(scoped_rows)
            if chosen:
                context = "\n\n---\n\n".join(
                    f"[{i}] {row['text']}" for i, row in enumerate(chosen, 1))
                sources = [{"sourceKey": row.get("sourceKey", ""),
                            "filename": row.get("filename", ""),
                            "section": source_section(row),
                            "pageStart": row.get("pageStart"),
                            "pageEnd": row.get("pageEnd"),
                            "citation": i}
                           for i, row in enumerate(chosen, 1)]
                return context, sources, None, meta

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
        first_query_rows = []
        # F15: variant text -> vector, kept so Step 5 (MMR) does not embed the
        # rewritten question a second time.
        query_vectors: Dict[str, list] = {}
        vectors = await asyncio.gather(*(get_embedding(q) for q in queries))
        for q, query_vector in zip(queries, vectors):
            logger.info(f"Embedding + searching: '{q[:60]}'")
            query_vectors[q] = query_vector
            if not query_vector:
                logger.warning(f"Empty embedding returned for query variant: '{q[:60]}'")
                continue

            search_args = {"owner": owner} if owner else {}
            if meta is None or meta == "notes":
                search_args["content_only"] = True
            if source_keys:
                search_args["source_keys"] = source_keys
            if chapter_key:
                search_args["chapter_key"] = chapter_key
            results = await search_vectors(
                session_id, query_vector, top_k=top_k,
                score_threshold=score_threshold, **search_args
            )
            logger.info(f"  → {len(results)} results")
            all_results.extend(results)
            if q == queries[0] and not first_query_rows:
                first_query_rows = results

        anchor_rows = []
        acronym_rows: Dict[str, Dict] = {}
        acronyms = _acronyms(question)
        if meta is None and not is_detail and (acronyms or _has_exact_anchor(question)):
            original_vector = query_vectors.get(question) or await get_embedding(question)
            if original_vector:
                search_args = {"owner": owner} if owner else {}
                search_args["content_only"] = True
                if source_keys:
                    search_args["source_keys"] = source_keys
                if chapter_key:
                    search_args["chapter_key"] = chapter_key
                broad = await search_vectors(session_id, original_vector, top_k=30,
                                             score_threshold=0.0, **search_args)
                anchor_rows = _exact_term_candidates(question, broad) if _has_exact_anchor(question) else []
                all_results.extend(anchor_rows)
                for word in acronyms:
                    if any(re.search(rf"\b{word}\b", r.get("text", "")) for r in all_results):
                        continue  # already covered by ordinary retrieval
                    hit = next((r for r in broad if re.search(rf"\b{word}\b", r.get("text", ""))), None)
                    if hit:
                        acronym_rows[word] = hit
                        all_results.append(hit)
                if anchor_rows:
                    logger.info("Exact-term candidates selected %s chunks", len(anchor_rows))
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

        if meta in ("notes", "summarise"):
            selected[:] = preserve_meta_coverage(meta, selected, first_query_rows, mmr_top_k)
            relevance_from_question_vector = False

        if meta is None and not is_detail and relevance_from_question_vector:
            cutoff = max(r["relevance"] for r in selected) - RELEVANCE_MARGIN
            selected[:] = [r for i, r in enumerate(selected) if i < minimum_passages(question, chat_history) or r["relevance"] >= cutoff]

        # Preserve precise literal anchors even when an unrelated vector scores higher.
        selected_ids = {(row.get("sourceKey"), row.get("chunk_index")) for row in selected}
        for row in anchor_rows:
            identity = (row.get("sourceKey"), row.get("chunk_index"))
            if identity not in selected_ids:
                row["relevance"] = row.get("score", 0)
                selected.append(row)
                selected_ids.add(identity)
        for word, row in acronym_rows.items():
            if not any(re.search(rf"\b{word}\b", r.get("text", "")) for r in selected):
                row["relevance"] = row.get("score", 0)
                selected.append(row)
        if meta is None:
            if is_formula_context_question(question):
                selected = await expand_adjacent_formula_chunks(session_id, selected, owner)
            else:
                await expand_adjacent_formula_chunks(session_id, selected[:2], owner, already=selected)

        if trace is not None:
            trace["selected"] = [dict(row) for row in selected]

        # Step 6: Build context string
        context_chunks = [f"[{i}] {r.get('text', '').strip()}" for i, r in enumerate(selected, 1) if r.get("text")]
        context = "\n\n---\n\n".join(context_chunks)

        # Step 7: Build sources list
        sources = [
            {
                "sourceKey": r.get("sourceKey", ""),
                "filename": r.get("filename", ""),  # Legacy index only; new writes omit names.
                "section": source_section(r),
                "pageStart": r.get("pageStart"),
                "pageEnd": r.get("pageEnd"),
                "citation": i,
            }
            for i, r in enumerate(selected, 1)
        ]

        # Step 8: Confidence from average similarity to the question vector (F24).
        # Same numbers MMR used as relevance. The only calibrated cutoff is CONFIDENCE_MEDIUM.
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






