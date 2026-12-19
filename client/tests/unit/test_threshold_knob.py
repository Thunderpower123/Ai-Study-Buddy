"""F28 experiment knob: RETRIEVAL_SCORE_THRESHOLD changes only the normal-question threshold."""
import importlib
from unittest.mock import MagicMock


def _reload_retrieve(monkeypatch, value):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    if value is None:
        monkeypatch.delenv("RETRIEVAL_SCORE_THRESHOLD", raising=False)
    else:
        monkeypatch.setenv("RETRIEVAL_SCORE_THRESHOLD", value)
    return importlib.reload(importlib.import_module("rag.retrieve"))


def test_default_threshold_is_the_calibrated_value(monkeypatch):
    rt = _reload_retrieve(monkeypatch, None)
    # F28: 0.5 -> 0.41, chosen on the calibration half only. Report-half recall 0.391 -> 0.609 (cached Groq,
    # one run, eval/results/calibration_stage1_ec1eec8.json and f28_t041_cached_ec1eec8_*.json).
    assert rt._get_retrieval_config(None, False)["score_threshold"] == 0.41


def test_env_overrides_normal_threshold_only(monkeypatch):
    try:
        rt = _reload_retrieve(monkeypatch, "0.42")
        assert rt._get_retrieval_config(None, False)["score_threshold"] == 0.42
        assert rt._get_retrieval_config(None, True)["score_threshold"] == 0.3     # detail unchanged
        assert rt._get_retrieval_config("summarise", False)["score_threshold"] == 0.0  # meta unchanged
    finally:
        _reload_retrieve(monkeypatch, None)
