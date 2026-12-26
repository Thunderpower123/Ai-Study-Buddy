"""F13: a dead Groq is skipped and callers keep the raw question."""
import asyncio
from types import SimpleNamespace

import httpx
import pytest
from groq import APIConnectionError

from chatbot.query_expander import expand_query
from chatbot.query_rewriter import rewrite_query
from llm import groq_client as gc


@pytest.fixture
def groq_off(monkeypatch):
    calls = []

    async def create(**kwargs):
        calls.append(1)
        raise APIConnectionError(request=httpx.Request("POST", "http://groq.test"))

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(gc, "client", fake)
    monkeypatch.setattr(gc, "_blocked_until", 0.0)
    monkeypatch.setattr(gc, "_failures", 0)
    return calls


def test_breaker_opens_after_three_failures(groq_off):
    async def run():
        for _ in range(5):
            assert await gc.groq_chat([]) == ""

    asyncio.run(run())
    assert len(groq_off) == 3


def test_questions_fall_back_when_groq_is_off(groq_off):
    history = [{"role": "user", "content": "What is a transformer?"}]
    question = "What about its losses?"

    async def run():
        assert await rewrite_query(question, history) == question
        assert await expand_query(question) == [question]

    asyncio.run(run())
