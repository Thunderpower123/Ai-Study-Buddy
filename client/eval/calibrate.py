"""F28: calibrate the retrieval score threshold and the confidence cutoffs from eval results. No API calls.

Rules, fixed before any candidate data was read (decision log, 19 Dec 2026):

Stage 1, score threshold. Input: the per-candidate rows of an eval result file (client/eval/results).
  Only the half asked for is used. Answerable questions count only if some candidate holds the gold
  evidence ("reachable"); unreachable ones (extraction lost the evidence) are counted, not scored.
  For each t on the grid: hit_rate = share of reachable answerable questions that keep a relevant
  candidate with score >= t; refusal_rate = share of unanswerable questions with no candidate >= t;
  J = hit_rate + refusal_rate - 1 (Youden). Pick the t with the highest J, the lowest t on ties.
  Choose on the calibration half only, then read the report half.

Stage 2, confidence cutoffs. Input: a confirmation run made at the chosen threshold. Per normal question
  (meta-commands excluded) the average relevance of the selected chunks; "good" means recall > 0.
  medium = the cutoff with the best Youden J between good and not-good questions (lowest on ties).
  high = the lowest cutoff >= medium where >= 90% of the questions at or above it are good and at least
  `min_support` questions sit there; None if there is none.

Run from client/:  python -m eval.calibrate eval/results/<file>.json --stage 1
                   python -m eval.calibrate eval/results/<file>.json --stage 2
"""
import argparse

from eval.common import RESULTS_DIR, read_json, write_json
from eval.score import mean

GRID = [round(0.30 + 0.01 * n, 2) for n in range(41)]
HIGH_PRECISION = 0.90


def threshold_sweep(items, grid, half, key="score"):
    pool = [i for i in items if i.get("half") == half and "candidates" in i]
    answerable, unanswerable, unreachable = [], [], 0
    for item in pool:
        if item["category"] == "unanswerable":
            unanswerable.append(item)
        elif any(c["relevant"] for c in item["candidates"]):
            answerable.append(item)
        else:
            unreachable += 1

    def passes(candidate, t):
        value = candidate.get(key)
        return value is not None and value >= t

    rows = []
    for t in grid:
        hit_rate = mean(any(c["relevant"] and passes(c, t) for c in i["candidates"]) for i in answerable)
        refusal_rate = mean(not any(passes(c, t) for c in i["candidates"]) for i in unanswerable)
        j = None if hit_rate is None or refusal_rate is None else round(hit_rate + refusal_rate - 1, 6)
        rows.append({"t": t, "hit_rate": hit_rate, "refusal_rate": refusal_rate, "j": j,
                     "n_answerable": len(answerable), "n_unanswerable": len(unanswerable),
                     "n_unreachable": unreachable})
    return rows


def pick_threshold(rows):
    scored = [r for r in rows if r["j"] is not None]
    if not scored:
        raise ValueError("need both reachable answerable and unanswerable questions in this half")
    return max(scored, key=lambda r: (r["j"], -r["t"]))["t"]


def _average_relevance(item):
    values = [s["relevance"] for s in item.get("selected", []) if s.get("relevance") is not None]
    return mean(values)


def _confidence_points(items, half):
    points = []
    for item in items:
        if item.get("half") != half or item.get("meta") is not None:
            continue
        if item.get("recall") is None:
            continue
        average = _average_relevance(item)
        if average is not None:
            points.append((average, item["recall"] > 0))
    return points


def confidence_cutoffs(items, half, min_support=5):
    points = _confidence_points(items, half)
    good = [a for a, g in points if g]
    bad = [a for a, g in points if not g]
    if not good or not bad:
        return None, None
    candidates = sorted({a for a, _ in points})

    def youden(c):
        return mean(a >= c for a in good) + mean(a < c for a in bad) - 1

    medium = max(candidates, key=lambda c: (round(youden(c), 6), -c))
    high = None
    for c in (c for c in candidates if c >= medium):
        above = [g for a, g in points if a >= c]
        if len(above) >= min_support and mean(above) >= HIGH_PRECISION:
            high = c
            break
    return medium, high


def label_table(items, half, medium, high):
    """Share of 'good' questions per confidence label, for the cutoffs given."""
    table = {"high": [], "medium": [], "low": []}
    for average, good in _confidence_points(items, half):
        if high is not None and average >= high:
            table["high"].append(good)
        elif medium is not None and average >= medium:
            table["medium"].append(good)
        else:
            table["low"].append(good)
    return {label: {"n": len(v), "good_rate": mean(v)} for label, v in table.items()}


def _fmt(x):
    return "-" if x is None else f"{x:.3f}"


def _show_rows(title, rows, chosen):
    print(f"\n{title}")
    print(f"  n answerable={rows[0]['n_answerable']}  unanswerable={rows[0]['n_unanswerable']}  "
          f"unreachable (not scored)={rows[0]['n_unreachable']}")
    print("  t      hit    refuse  J")
    for r in rows:
        if r["t"] in chosen or round(r["t"] * 100) % 5 == 0:
            mark = "  <-- chosen" if r["t"] == chosen[0] else "  <-- app default" if r["t"] == 0.5 else ""
            print(f"  {r['t']:.2f}  {_fmt(r['hit_rate'])}  {_fmt(r['refusal_rate'])}   {_fmt(r['j'])}{mark}")


def stage1(items, out_name):
    result = {}
    for key in ("score", "cosine"):
        calibration = threshold_sweep(items, GRID, "calibration", key)
        report = threshold_sweep(items, GRID, "report", key)
        chosen = pick_threshold(calibration)
        _show_rows(f"[{key}] calibration half (threshold chosen here)", calibration, (chosen, 0.5))
        _show_rows(f"[{key}] report half (read only, never used to choose)", report, (chosen, 0.5))
        print(f"  -> chosen on calibration half: {chosen:.2f}")
        result[key] = {"chosen": chosen, "calibration": calibration, "report": report}
    write_json(RESULTS_DIR / out_name, result)
    print(f"\nSaved {RESULTS_DIR / out_name}")
    print("Offline hit/refuse rates are candidate-level proxies, not recall: confirm with a real run "
          "at the chosen threshold (RETRIEVAL_SCORE_THRESHOLD=<t>), cached Groq, and compare on the report half.")


def stage2(items, out_name):
    medium, high = confidence_cutoffs(items, "calibration")
    print(f"calibration half: medium cutoff {_fmt(medium)}  high cutoff {_fmt(high)}  (current app: 0.600 / 0.800)")
    result = {"medium": medium, "high": high}
    for name, (m, h) in {"current 0.6/0.8": (0.6, 0.8), "calibrated": (medium, high)}.items():
        for half in ("calibration", "report"):
            table = label_table(items, half, m, h)
            print(f"\n{name}, {half} half")
            for label, v in table.items():
                print(f"  {label:6} n={v['n']:3}  good_rate={_fmt(v['good_rate'])}")
            result[f"{name} / {half}"] = table
    write_json(RESULTS_DIR / out_name, result)
    print(f"\nSaved {RESULTS_DIR / out_name}")


def main():
    args = argparse.ArgumentParser()
    args.add_argument("results", help="an eval result file from eval/results")
    args.add_argument("--run", type=int, default=1)
    args.add_argument("--stage", type=int, choices=(1, 2), default=1)
    opts = args.parse_args()
    data = read_json(opts.results)
    items = data["runs"][opts.run - 1]["items"]
    print(f"{opts.results}\n  commit {data['commit']} dirty={data['dirty']} threshold={data['threshold']} "
          f"groq_cache={data.get('groq_cache')} run={opts.run}")
    name = f"calibration_stage{opts.stage}_{data['commit']}.json"
    (stage1 if opts.stage == 1 else stage2)(items, name)


if __name__ == "__main__":
    main()
