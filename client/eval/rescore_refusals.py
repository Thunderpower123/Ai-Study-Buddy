"""Re-score refusal rates from saved answers with the current (widened) detector. No API calls.

Run from client/ in the eval venv:  python -m eval.rescore_refusals eval/local/answers_9110e90_20261215_1625.json
"""
import sys

from eval.common import read_json
from eval.score import is_refusal, mean, spread


def main(path):
    data = read_json(path)
    rates, newly = [], []
    for n, run in enumerate(data["runs"], 1):
        ok = [r for r in run if not r.get("error")]
        for r in ok:
            r["refused_now"] = is_refusal(r.get("answer"))
            if r["refused_now"] and not r.get("refused"):
                newly.append((n, r["id"]))
        rates.append({
            "correct_refusal": mean(r["refused_now"] for r in ok if r["category"] == "unanswerable"),
            "false_refusal": mean(r["refused_now"] for r in ok if r["category"] != "unanswerable"),
        })
        print(f"run {n}: correct_refusal {rates[-1]['correct_refusal']:.3f}  false_refusal {rates[-1]['false_refusal']:.3f}")
    print("false_refusal", spread(r["false_refusal"] for r in rates))
    print("newly flagged as refusals (run, id):", newly)


if __name__ == "__main__":
    main(sys.argv[1])
