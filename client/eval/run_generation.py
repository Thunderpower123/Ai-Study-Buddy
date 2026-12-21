"""Answer the gold questions with the app's own run_chat and keep the answers and contexts.

Run from client/ in the app venv:  python -m eval.run_generation            (3 runs)
                                   python -m eval.run_generation --limit 3 --runs 1
"""
import argparse
import asyncio
from datetime import datetime

import chatbot.chat_service as chat
import rag.retrieve
from chatbot.intent_detector import warmup_intent_cache
from config.settings import settings
from eval.common import (EVAL_DIR, LOCAL_DIR, RESULTS_DIR, SESSION_ID, force_temperature_zero, git_state,
                         read_json, watch_errors, write_json)
from eval.run_retrieval import previous_turn, with_retries
from eval.score import is_refusal, mean, spread
from schemas.query import QueryRequest


state = {"history": [], "context": ""}
_retrieve = chat.retrieve_chunks


async def history_for_item(session_id):
    return list(state["history"])


async def keep_no_history(session_id, history):
    return None


async def retrieve_and_record(question, session_id, history, owner=None):
    args = {"owner": owner} if owner else {}
    out = await _retrieve(question, session_id, history, **args)
    state["context"] = out[0]
    return out


def refusal_rates(records):
    """A refusal is the not-found sentence near the start of the answer."""
    ok = [r for r in records if not r.get("error")]
    return {
        "correct_refusal": mean(r["refused"] for r in ok if r["category"] == "unanswerable"),
        "false_refusal": mean(r["refused"] for r in ok if r["category"] != "unanswerable"),
    }


async def answer(item, errors):
    async def call():
        state["context"] = ""
        return await chat.run_chat(QueryRequest(question=item["q"], session_id=SESSION_ID, owner="eval"))

    response, error = await with_retries(errors, call)
    record = {"id": item["id"], "category": item["category"], "question": item["q"],
              "reference": item.get("answer")}
    if error:
        record["error"] = error
    else:
        context = state["context"]
        record.update(answer=response.answer, contexts=context.split("\n\n---\n\n") if context.strip() else [],
                      refused=is_refusal(response.answer))
    return record


async def main():
    args = argparse.ArgumentParser()
    args.add_argument("--runs", type=int, default=3)
    args.add_argument("--limit", type=int, help="first N questions only (not a baseline)")
    args.add_argument("--pause", type=float, default=4.0)
    args.add_argument("--no-cache", action="store_true",
                      help="call Groq live every time (measures real run-to-run variance); saved replies untouched")
    opts = args.parse_args()

    gold = read_json(EVAL_DIR / "gold_set.json")
    items = gold["items"][:opts.limit] if opts.limit else gold["items"]
    cache_file = LOCAL_DIR / "prev_answers.json"
    cache = read_json(cache_file) if cache_file.exists() else {}

    errors = watch_errors()
    force_temperature_zero(use_cache=not opts.no_cache)
    chat.get_chat_history = history_for_item
    chat.save_chat_history = keep_no_history
    chat.retrieve_chunks = retrieve_and_record
    await warmup_intent_cache()

    meta = {**git_state(), "model": settings.OPENAI_CHAT_MODEL, "partial": bool(opts.limit),
            "threshold": rag.retrieve.NORMAL_SCORE_THRESHOLD, "groq_cache": not opts.no_cache}
    stamp = f"{meta['commit']}_{datetime.now():%Y%m%d_%H%M}"
    answers_file = LOCAL_DIR / f"answers_{stamp}.json"  # holds document text: stays local
    runs, rates = [], []
    for number in range(1, opts.runs + 1):
        print(f"Run {number}/{opts.runs}")
        records = []
        for item in items:
            state["history"] = await previous_turn(item, cache, errors) if item.get("prev") else []
            record = await answer(item, errors)
            records.append(record)
            print(f"  {item['id']} {item['category']:12} "
                  f"{'ERROR' if record.get('error') else 'refused' if record['refused'] else 'answered'}")
            await asyncio.sleep(opts.pause)
        runs.append(records)
        rates.append(refusal_rates(records))
        write_json(answers_file, {**meta, "runs": runs})
        write_json(RESULTS_DIR / f"refusals_{stamp}.json", {
            **meta,
            "correct_refusal": spread(r["correct_refusal"] for r in rates),
            "false_refusal": spread(r["false_refusal"] for r in rates),
            "errors": sum(1 for run in runs for r in run if r.get("error")),
            "refused_ids": [[r["id"] for r in run if r.get("refused")] for run in runs],
        })

    for key in ("correct_refusal", "false_refusal"):
        print(f"{key:16} {spread(r[key] for r in rates)}")
    print(f"Saved {answers_file}")


if __name__ == "__main__":
    asyncio.run(main())
