"""Pure scoring logic for the RAG eval (roadmap 6.2 and 6.3). No network, no settings."""
import hashlib
import re
from collections import Counter

COVERAGE = 0.8   # share of evidence words that must sit close together in a chunk
MIN_WORDS = 6    # shorter evidence must appear exactly

# A refusal anywhere in the answer, including partial ones ("could not find a specific X in your notes",
# "the notes do not specify ..."). The old detector only matched one phrase in the first 250 characters.
REFUSAL = re.compile(
    r"(?:not|n.t)\s+find\b[^.\n]{0,60}\bin\s+(?:your|the)\s+notes"
    r"|do(?:es)?\s*(?:not|n.t)\s+(?:specify|describe)",
    re.I,
)


def is_refusal(answer):
    return bool(REFUSAL.search(answer or ""))


def data_sha256(path):
    """Content hash that ignores Windows (CRLF) vs Linux (LF) line endings, so reports agree across machines."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def words(text):
    return re.findall(r"\w+", (text or "").lower())


def contains(chunk, evidence):
    """A chunk counts if it holds the gold sentence, or covers most of its words."""
    ev = words(evidence)
    if not ev:
        return False
    ch = words(chunk)
    if "".join(ev) in "".join(ch):
        return True
    if len(ev) < MIN_WORDS:
        return False
    need = Counter(ev)
    size = int(len(ev) * 1.5) + 2
    for start in range(max(1, len(ch) - size + 1)):
        hit = sum((need & Counter(ch[start:start + size])).values())
        if hit / len(ev) >= COVERAGE:
            return True
    return False


def is_relevant(chunk, doc_file, evidence):
    return chunk.get("filename") == doc_file and any(contains(chunk.get("text", ""), e) for e in evidence)


def item_metrics(evidence, doc_file, selected):
    """Recall, precision and reciprocal rank for one question. `selected` is in MMR order."""
    flags = [is_relevant(c, doc_file, evidence) for c in selected]
    found = sum(
        any(c.get("filename") == doc_file and contains(c.get("text", ""), e) for c in selected)
        for e in evidence
    )
    first = next((i for i, f in enumerate(flags, 1) if f), None)
    return {
        "recall": found / len(evidence),
        "precision": sum(flags) / len(flags) if flags else 0.0,
        "rr": 1 / first if first else 0.0,
    }


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def retrieval_summary(records):
    """Records without metrics (no evidence, or a failed call) are left out."""
    scored = [r for r in records if r.get("recall") is not None]
    groups = {}
    for r in scored:
        groups.setdefault(r["category"], []).append(r)
    return {
        "scored": len(scored),
        "errors": sum(1 for r in records if r.get("error")),
        "recall": mean(r["recall"] for r in scored),
        "precision": mean(r["precision"] for r in scored),
        "mrr": mean(r["rr"] for r in scored),
        "by_category": {
            name: {"n": len(rs), "recall": mean(x["recall"] for x in rs), "mrr": mean(x["rr"] for x in rs)}
            for name, rs in sorted(groups.items())
        },
    }


def intent_summary(rows):
    """rows: dicts with expected, predicted and error."""
    ok = [r for r in rows if not r.get("error")]
    classes = sorted({r["expected"] for r in ok})
    return {
        "scored": len(ok),
        "errors": len(rows) - len(ok),
        "accuracy": mean(r["expected"] == r["predicted"] for r in ok),
        "per_class": {c: mean(r["predicted"] == c for r in ok if r["expected"] == c) for c in classes},
        "confusion": {c: dict(Counter(r["predicted"] for r in ok if r["expected"] == c)) for c in classes},
    }


def spread(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"mean": mean(values), "min": min(values), "max": max(values)}


def quantiles(values):
    values = sorted(values)
    if not values:
        return None

    def pick(q):
        return values[round(q * (len(values) - 1))]

    return {"n": len(values), "min": values[0], "p25": pick(0.25), "p50": pick(0.5),
            "p75": pick(0.75), "p95": pick(0.95), "max": values[-1]}


def split_half(items):
    """F28 protocol: map each item id to "calibration" or "report".

    Fixed by rule, never by looking at scores: inside each category the ids are sorted and alternate
    calibration, report, calibration, ... Thresholds are chosen on the calibration half and the
    result is reported on the report half. Needs no data, so it cannot be tuned after the fact.
    """
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate item ids in the gold set")
    groups = {}
    for item in items:
        groups.setdefault(item["category"], []).append(item["id"])
    halves = {}
    for members in groups.values():
        for n, item_id in enumerate(sorted(members)):
            halves[item_id] = "calibration" if n % 2 == 0 else "report"
    return halves
