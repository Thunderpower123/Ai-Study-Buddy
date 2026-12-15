"""Score saved answers with Ragas: faithfulness, answer relevancy, context recall.

Run from client/ in venv-eval:  python -m eval.run_ragas --limit 1     (smoke test)
                                python -m eval.run_ragas               (newest answers file)
"""
import argparse
import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.embeddings.base import embedding_factory
from ragas.llms import llm_factory
from ragas.metrics.collections import AnswerRelevancy, ContextRecall, Faithfulness

from eval.common import EVAL_DIR, LOCAL_DIR, RESULTS_DIR, read_json, write_json

JUDGE_MODEL = "gpt-6-luna"
EMBEDDING_MODEL = "text-embedding-3-small"
METRICS = ("faithfulness", "answer_relevancy", "context_recall")


def build_metrics(client):
    llm = llm_factory(JUDGE_MODEL, client=client, max_tokens=4096, reasoning_effort="none")
    # Ragas forces temperature 1.0 on gpt-5+ models. With reasoning off the model
    # accepts 0, which the roadmap requires for eval runs.
    mapped = llm._map_openai_params
    llm._map_openai_params = lambda: {**mapped(), "temperature": 0}
    embeddings = embedding_factory("openai", model=EMBEDDING_MODEL, client=client)
    return {"faithfulness": Faithfulness(llm=llm),
            "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings),
            "context_recall": ContextRecall(llm=llm)}


def inputs(record):
    """Which metrics apply. Refusals, unanswerable items and errors are not judged."""
    if record.get("error") or record.get("refused") or record["category"] == "unanswerable":
        return {}
    q, a, ctx, ref = record["question"], record["answer"], record["contexts"], record.get("reference")
    out = {}
    if ctx:
        out["faithfulness"] = {"user_input": q, "response": a, "retrieved_contexts": ctx}
    if ref:  # questions with a reference answer, not notes/quiz/summary requests
        out["answer_relevancy"] = {"user_input": q, "response": a}
        out["context_recall"] = {"user_input": q, "retrieved_contexts": ctx or [""], "reference": ref}
    return out


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


async def main():
    args = argparse.ArgumentParser()
    args.add_argument("--file", help="answers file; default is the newest")
    args.add_argument("--limit", type=int, help="first N judgeable answers of run 1 only")
    opts = args.parse_args()

    load_dotenv(EVAL_DIR.parent / ".env")
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY not found in client/.env")
    files = sorted(LOCAL_DIR.glob("answers_*.json"), key=lambda p: p.stat().st_mtime)
    if not (opts.file or files):
        raise SystemExit("Run python -m eval.run_generation first.")
    path = opts.file or files[-1]
    data = read_json(path)
    runs = data["runs"]
    if opts.limit:
        runs = [[r for r in runs[0] if inputs(r)][:opts.limit]]

    metrics = build_metrics(AsyncOpenAI())
    stem = os.path.basename(path).replace("answers_", "ragas_")
    out_file = RESULTS_DIR / (f"smoke_{stem}" if opts.limit else stem)
    report = {"commit": data["commit"], "answer_model": data["model"], "judge_model": JUDGE_MODEL,
              "partial": bool(opts.limit) or data["partial"], "errors": 0, "runs": []}
    for number, records in enumerate(runs, 1):
        print(f"Run {number}/{len(runs)}")
        rows = []
        for record in records:
            row = {"id": record["id"]}
            for name, kwargs in inputs(record).items():
                try:
                    row[name] = round(float((await metrics[name].ascore(**kwargs)).value), 4)
                except Exception as exc:  # keep going; a failed judgement is counted, not scored
                    report["errors"] += 1
                    print(f"  {record['id']} {name} ERROR {type(exc).__name__}: {str(exc)[:200]}")
            if len(row) > 1:
                print("  " + "  ".join(f"{k}={v}" for k, v in row.items()))
                rows.append(row)
        report["runs"].append({"means": {m: mean(r.get(m) for r in rows) for m in METRICS}, "items": rows})
        write_json(out_file, report)

    print("\nResults (mean, min, max)")
    for name in METRICS:
        values = [r["means"][name] for r in report["runs"] if r["means"][name] is not None]
        if values:
            print(f"  {name:18} {mean(values):.3f}  {min(values):.3f}  {max(values):.3f}")
    print(f"  errors             {report['errors']}\nSaved {out_file}")


if __name__ == "__main__":
    asyncio.run(main())
