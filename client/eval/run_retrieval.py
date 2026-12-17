"""Retrieval and intent baseline: gold questions and intent queries, repeated runs.

Run from client/:  python -m eval.run_retrieval            (3 runs, everything)
                   python -m eval.run_retrieval --limit 3 --runs 1   (quick check)
"""
import argparse
import asyncio
import time
from datetime import datetime

import rag.retrieve
from chatbot.intent_detector import warmup_intent_cache
from chatbot.prompt_builder import build_prompt
from config.settings import settings
from eval.common import (EVAL_DIR, LOCAL_DIR, RESULTS_DIR, SESSION_ID, force_temperature_zero, git_state,
                         read_json, watch_errors, write_json)
from eval.score import (data_sha256, intent_summary, is_relevant, item_metrics, quantiles, retrieval_summary,
                        spread)
from llm.openai_client import get_chat_response

captured = {}
_search = rag.retrieve.search_vectors
_mmr = rag.retrieve.mmr_select


async def search_and_record(session_id, query_vector, top_k=5, score_threshold=0.5):
    """Fetch without a threshold to see every score, then apply the app's threshold unchanged."""
    results = await _search(session_id, query_vector, top_k=top_k, score_threshold=-1.0)
    captured.setdefault("candidates", []).extend(results)
    return [r for r in results if r["score"] >= score_threshold]


def mmr_and_record(query_vector, candidates, top_k):
    captured["selected"] = _mmr(query_vector, candidates, top_k=top_k)
    return captured["selected"]


async def retrieve(question, history):
    captured.clear()
    context, sources, confidence, meta = await rag.retrieve.retrieve_chunks(question, SESSION_ID, history)
    selected = captured.get("selected")
    if selected is None:  # MMR was skipped
        selected = [{"text": t, "filename": s["filename"]}
                    for t, s in zip(context.split("\n\n---\n\n"), sources)] if context else []
    return context, selected, confidence, meta


async def with_retries(errors, call):
    """Retry when the app logged an error, so an outage or rate limit is not scored as a miss."""
    for attempt in range(3):
        errors.messages.clear()
        try:
            result = await call()
        except Exception as exc:  # F3: dependency failures now raise instead of returning empty
            errors.messages.append(f"{type(exc).__name__}: {exc}")
            result = None
        if not errors.messages:
            return result, None
        if attempt < 2:
            await asyncio.sleep(30)
    return None, errors.messages[0]


async def previous_turn(item, cache, errors):
    """Follow-ups need the earlier turn. Answer it once with the app, then reuse it."""
    if item["id"] not in cache:
        async def call():
            context, _, _, meta = await retrieve(item["prev"], [])
            messages, mode = await build_prompt(item["prev"], context, [], resolved_meta=meta)
            return await get_chat_response(messages, mode)

        answer, error = await with_retries(errors, call)
        if error:
            raise SystemExit(f"Could not build history for {item['id']}: {error}")
        cache[item["id"]] = answer
        write_json(LOCAL_DIR / "prev_answers.json", cache)
    return [{"role": "user", "content": item["prev"]}, {"role": "assistant", "content": cache[item["id"]]}]


async def run_once(gold, intents, errors, cache, pause, scores):
    records = []
    for item in gold["items"]:
        history = await previous_turn(item, cache, errors) if item.get("prev") else []

        async def call():
            start = time.perf_counter()
            out = await retrieve(item["q"], history)
            return (*out, time.perf_counter() - start)

        out, error = await with_retries(errors, call)
        record = {"id": item["id"], "category": item["category"], "doc": item.get("doc")}
        if error:
            record["error"] = error
        else:
            _, selected, confidence, meta, seconds = out
            evidence = [e[1] for e in item.get("evidence", [])]
            doc_file = gold["docs"].get(item.get("doc"))
            record.update(confidence=confidence, meta=meta, seconds=round(seconds, 2), selected=[
                {"file": c.get("filename"), "chunk": c.get("chunk_index"), "score": round(c.get("score", 0), 4)}
                for c in selected])
            if evidence:
                record.update(item_metrics(evidence, doc_file, selected))
                if meta is None:  # meta-command sweeps are not comparable to questions
                    unique = {}
                    for c in captured.get("candidates", []):
                        key = (c["filename"], c["chunk_index"])
                        if key not in unique or c["score"] > unique[key]["score"]:
                            unique[key] = c
                    for c in unique.values():
                        label = "relevant" if is_relevant(c, doc_file, evidence) else "irrelevant"
                        scores[label].append(round(c["score"], 4))
        records.append(record)
        print(f"  {item['id']} {item['category']:12} recall={record.get('recall', '-')}"
              f"{'  ERROR' if error else ''}")
        await asyncio.sleep(pause)

    rows = []
    for qid, query, expected, trap in intents:
        out, error = await with_retries(errors, lambda: build_prompt(query, "", []))
        rows.append({"id": qid, "expected": expected, "trap": trap,
                     "predicted": None if error else out[1], "error": error})
    return {"retrieval": retrieval_summary(records), "intent": intent_summary(rows),
            "items": records, "intent_items": rows}


async def main():
    args = argparse.ArgumentParser()
    args.add_argument("--runs", type=int, default=3)
    args.add_argument("--limit", type=int, help="first N questions and intents only (not a baseline)")
    args.add_argument("--pause", type=float, default=4.0, help="seconds between questions (rate limits)")
    opts = args.parse_args()

    if not (LOCAL_DIR / "chunks.json").exists():
        raise SystemExit("Run python -m eval.ingest_corpus first.")
    gold = read_json(EVAL_DIR / "gold_set.json")
    intents = read_json(EVAL_DIR / "intent_set.json")["items"]
    if opts.limit:
        gold["items"], intents = gold["items"][:opts.limit], intents[:opts.limit]
    cache_file = LOCAL_DIR / "prev_answers.json"
    cache = read_json(cache_file) if cache_file.exists() else {}

    errors = watch_errors()
    force_temperature_zero()
    rag.retrieve.search_vectors = search_and_record
    rag.retrieve.mmr_select = mmr_and_record
    await warmup_intent_cache()

    report = {**git_state(), "started": datetime.now().isoformat(timespec="seconds"),
              # the gold set may be untracked, so pin the data files by content
              "data_sha256": {f: data_sha256(EVAL_DIR / f)
                              for f in ("gold_set.json", "intent_set.json")},
              "partial": bool(opts.limit), "temperature": 0,
              "threshold": rag.retrieve.NORMAL_SCORE_THRESHOLD,
              "models": {"chat": settings.OPENAI_CHAT_MODEL, "embedding": settings.OPENAI_EMBEDDING_MODEL,
                         "helper": settings.GROQ_MODEL}, "runs": []}
    name = "partial" if opts.limit else "baseline"
    out_file = RESULTS_DIR / f"{name}_{report['commit']}_{datetime.now():%Y%m%d_%H%M}.json"

    scores = {"relevant": [], "irrelevant": []}
    for number in range(1, opts.runs + 1):
        print(f"Run {number}/{opts.runs}")
        report["runs"].append(await run_once(gold, intents, errors, cache, opts.pause, scores))
        runs = report["runs"]
        report["overall"] = {
            **{m: spread(r["retrieval"][m] for r in runs) for m in ("recall", "precision", "mrr")},
            "intent_accuracy": spread(r["intent"]["accuracy"] for r in runs),
            "errors": sum(r["retrieval"]["errors"] + r["intent"]["errors"] for r in runs),
        }
        report["score_distribution"] = {k: quantiles(v) for k, v in scores.items()}
        report["retrieval_seconds"] = quantiles([i["seconds"] for r in runs for i in r["items"] if "seconds" in i])
        write_json(out_file, report)  # saved after every run

    print("\nResults (mean, min, max)")
    for key, value in report["overall"].items():
        if isinstance(value, dict):
            print(f"  {key:16} {value['mean']:.3f}  {value['min']:.3f}  {value['max']:.3f}")
        else:
            print(f"  {key:16} {value}")
    print(f"Saved {out_file}")


if __name__ == "__main__":
    asyncio.run(main())
