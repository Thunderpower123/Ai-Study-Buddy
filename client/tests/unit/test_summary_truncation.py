"""A summary that hits the token cap must never be stored cut off mid-sentence."""
import asyncio
import importlib
from unittest.mock import MagicMock


def _client(monkeypatch, *replies):
    summaries = importlib.import_module("rag.summaries")
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        text, reason = replies[len(calls) - 1]
        return MagicMock(choices=[MagicMock(finish_reason=reason, message=MagicMock(content=text))])

    client = MagicMock()
    client.chat.completions.create = create
    monkeypatch.setattr(summaries, "client", client)
    return summaries, calls


def test_truncated_summary_is_retried_shorter(monkeypatch):
    summaries, calls = _client(monkeypatch, ("Pins are kept so dependency changes", "length"),
                               ("Short complete summary.", "stop"))
    assert asyncio.run(summaries.summarize_text("t", "l")) == "Short complete summary."
    assert len(calls) == 2


def test_still_truncated_summary_ends_at_a_complete_sentence(monkeypatch):
    cut = ("First point. Version 1.5 is set.\n- Exact pins are kept so dependency changes", "length")
    summaries, _ = _client(monkeypatch, cut, cut)
    assert asyncio.run(summaries.summarize_text("t", "l")) == "First point. Version 1.5 is set."


def test_complete_summary_uses_one_call(monkeypatch):
    summaries, calls = _client(monkeypatch, ("Done.", "stop"))
    assert asyncio.run(summaries.summarize_text("t", "l")) == "Done."
    assert len(calls) == 1
