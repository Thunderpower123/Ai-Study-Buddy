"""F28: threshold and confidence-cutoff calibration. Rules are fixed in advance (see eval/calibrate.py)."""


def _items():
    return [
        # answerable, reachable: relevant candidate at 0.45
        {"id": "a", "category": "single", "half": "calibration",
         "candidates": [{"score": 0.45, "cosine": 0.40, "relevant": True},
                        {"score": 0.30, "cosine": 0.30, "relevant": False}]},
        # answerable, reachable: relevant candidate at 0.60
        {"id": "b", "category": "single", "half": "calibration",
         "candidates": [{"score": 0.60, "cosine": 0.58, "relevant": True}]},
        # unanswerable: two irrelevant candidates, the better one at 0.55
        {"id": "u", "category": "unanswerable", "half": "calibration",
         "candidates": [{"score": 0.40, "cosine": 0.40, "relevant": False},
                        {"score": 0.55, "cosine": 0.50, "relevant": False}]},
        # answerable but unreachable (evidence lost in extraction): no relevant candidate at all
        {"id": "x", "category": "single", "half": "calibration",
         "candidates": [{"score": 0.70, "cosine": 0.60, "relevant": False}]},
        # other half: must be ignored when asked for the calibration half
        {"id": "r", "category": "single", "half": "report",
         "candidates": [{"score": 0.10, "cosine": 0.10, "relevant": True}]},
    ]


def test_sweep_counts_only_reachable_answerable_and_unanswerable_items():
    from eval.calibrate import threshold_sweep

    rows = threshold_sweep(_items(), [0.40, 0.50, 0.56, 0.61], half="calibration")
    by_t = {r["t"]: r for r in rows}
    assert by_t[0.40]["hit_rate"] == 1.0 and by_t[0.40]["refusal_rate"] == 0.0
    assert by_t[0.50]["hit_rate"] == 0.5 and by_t[0.50]["refusal_rate"] == 0.0
    assert by_t[0.56]["hit_rate"] == 0.5 and by_t[0.56]["refusal_rate"] == 1.0
    assert by_t[0.61]["hit_rate"] == 0.0 and by_t[0.61]["refusal_rate"] == 1.0
    assert by_t[0.56]["j"] == 0.5
    assert all(r["n_answerable"] == 2 and r["n_unanswerable"] == 1 and r["n_unreachable"] == 1 for r in rows)


def test_pick_threshold_takes_best_j_and_the_lowest_t_on_ties():
    from eval.calibrate import pick_threshold, threshold_sweep

    rows = threshold_sweep(_items(), [0.40, 0.50, 0.56, 0.58, 0.61], half="calibration")
    assert pick_threshold(rows) == 0.56  # J 0.5 at 0.56 and 0.58; lowest wins


def test_sweep_can_use_the_cosine_instead_of_the_per_variant_score():
    from eval.calibrate import threshold_sweep

    rows = threshold_sweep(_items(), [0.45, 0.55], half="calibration", key="cosine")
    by_t = {r["t"]: r for r in rows}
    assert by_t[0.45]["hit_rate"] == 0.5 and by_t[0.45]["refusal_rate"] == 0.0   # a (0.40) drops, u (0.50) stays
    assert by_t[0.55]["hit_rate"] == 0.5 and by_t[0.55]["refusal_rate"] == 1.0


def test_sweep_uses_the_requested_half_only():
    from eval.calibrate import threshold_sweep

    rows = threshold_sweep(_items(), [0.05], half="report")
    assert rows[0]["n_answerable"] == 1 and rows[0]["n_unanswerable"] == 0


def _scored(avgs_and_hits):
    return [{"id": f"i{n}", "category": "single", "half": "calibration", "recall": 1.0 if hit else 0.0,
             "selected": [{"relevance": avg}]} for n, (avg, hit) in enumerate(avgs_and_hits)]


def test_confidence_cutoffs_from_average_relevance():
    from eval.calibrate import confidence_cutoffs

    hits = [(0.62, True), (0.65, True), (0.70, True), (0.72, True), (0.75, True), (0.80, True)]
    misses = [(0.40, False), (0.45, False), (0.50, False), (0.55, False), (0.68, False)]
    medium, high = confidence_cutoffs(_scored(hits + misses), half="calibration", min_support=3)
    assert medium == 0.62   # best Youden J (sens 1.0, spec 0.8)
    assert high == 0.70     # lowest value where >= 90% of items at or above it are good (4 of 4)
    assert high >= medium


def test_confidence_cutoffs_return_none_for_high_when_no_value_is_reliable_enough():
    from eval.calibrate import confidence_cutoffs

    mixed = [(0.60, True), (0.61, False), (0.62, True), (0.63, False), (0.64, True), (0.65, False)]
    medium, high = confidence_cutoffs(_scored(mixed), half="calibration", min_support=3)
    assert medium is not None
    assert high is None
