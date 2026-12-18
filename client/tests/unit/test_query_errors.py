"""F18: a pipeline failure is a real HTTP error, never a success=False 200 answer."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def cs(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("chatbot.chat_service")


def _body():
    return MagicMock(
        get_session_id=lambda: "s1",
        get_user_profile=lambda: None,
        get_mode_hint=lambda: None,
        get_history=lambda: [],
        question="what is a transformer?",
    )


def test_pipeline_failure_raises_http_error(cs, monkeypatch):
    async def boom(_):
        raise RuntimeError("redis down")

    monkeypatch.setattr(cs, "get_chat_history", boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(cs.run_chat(_body()))
    assert exc.value.status_code >= 500
    assert "redis down" not in str(exc.value.detail)  # no internals leaked


def test_empty_llm_answer_raises_http_error(cs, monkeypatch):
    async def history(_):
        return []

    async def retrieve(*a, **k):
        return "some context", [], "high", None

    async def build(*a, **k):
        return [], "grounded"

    async def empty_answer(*a, **k):
        return ""

    monkeypatch.setattr(cs, "get_chat_history", history)
    monkeypatch.setattr(cs, "retrieve_chunks", retrieve)
    monkeypatch.setattr(cs, "build_prompt", build)
    monkeypatch.setattr(cs, "get_chat_response", empty_answer)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(cs.run_chat(_body()))
    assert exc.value.status_code >= 500
