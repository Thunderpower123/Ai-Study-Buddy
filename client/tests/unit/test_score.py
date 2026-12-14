"""Scoring logic of the RAG eval (C13). Offline."""
from eval.score import contains, intent_summary, item_metrics, retrieval_summary

GOLD = "The client machine is just a frontend and has no database calls."


def chunk(text, filename="a.pdf"):
    return {"text": text, "filename": filename}


def test_contains_ignores_case_and_spacing():
    assert contains("x THE   client machine is just a\nfrontend and has no database calls y", GOLD)


def test_contains_tolerates_a_page_marker_inside_the_sentence():
    assert contains("The client machine is just a --- Page 3 --- frontend and has no database calls.", GOLD)


def test_contains_rejects_scattered_words():
    text = "The client " + "filler " * 30 + "machine is just " + "filler " * 30 + "a frontend with no calls"
    assert not contains(text, GOLD)


def test_short_evidence_must_be_exact():
    assert contains("SQL uses Vertical (Scale-up) growth", "Vertical (Scale-up)")
    assert not contains("vertical lines and a scale", "Vertical (Scale-up)")


def test_item_metrics_rank_recall_and_precision():
    selected = [chunk("nothing here"), chunk(GOLD), chunk(GOLD, "other.pdf")]
    result = item_metrics([GOLD, "a sentence that is nowhere in any chunk"], "a.pdf", selected)
    assert result == {"recall": 0.5, "precision": 1 / 3, "rr": 0.5}


def test_item_metrics_nothing_retrieved():
    assert item_metrics([GOLD], "a.pdf", []) == {"recall": 0.0, "precision": 0.0, "rr": 0.0}


def test_failed_calls_are_not_counted_as_misses():
    records = [{"category": "single", "recall": 1.0, "precision": 1.0, "rr": 1.0},
               {"category": "single", "error": "rate limit"}]
    summary = retrieval_summary(records)
    assert (summary["scored"], summary["errors"], summary["recall"]) == (1, 1, 1.0)


def test_intent_accuracy_and_confusion():
    rows = [{"expected": "quiz", "predicted": "quiz"}, {"expected": "quiz", "predicted": "grounded"},
            {"expected": "grounded", "predicted": None, "error": "x"}]
    summary = intent_summary(rows)
    assert summary["accuracy"] == 0.5
    assert summary["confusion"]["quiz"] == {"quiz": 1, "grounded": 1}
    assert summary["errors"] == 1
