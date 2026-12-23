"""The evaluation scorer resolves opaque source keys on fetched neighbors."""
import importlib
from unittest.mock import MagicMock


def test_fetched_neighbor_is_scored_against_its_eval_filename(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    module = importlib.import_module("eval.run_retrieval")
    rows = module.resolve_selected_files([{"text": "Ns = 120 f / P (rpm)",
                                           "sourceKey": "eval-mach", "chunk_index": 13}],
                                          {"mach": "Machines.pdf"})
    assert rows[0]["filename"] == "Machines.pdf"
