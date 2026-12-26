"""C6: run_chat stops at the token budget and the meta-command limit."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def cs(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    module = importlib.import_module("chatbot.chat_service")

    async def history(_):
        return []

    async def route(*a, **k):
        return "document_question"

    monkeypatch.setattr(module, "get_chat_history", history)
    monkeypatch.setattr(module, "route_message", route)
    return module


def _body():
    return MagicMock(
        get_session_id=lambda: "s1",
        get_user_profile=lambda: None,
        get_mode_hint=lambda: None,
        get_history=lambda: [],
        question="make a quiz on transformers",
        owner="a" * 64,
        scopeDocumentKeys=None,
        scopeChapter=None,
    )


def _must_not_run(name):
    async def fail(*a, **k):
        raise AssertionError(f"{name} was called")

    return fail


def test_spent_budget_returns_429_before_retrieval(cs, monkeypatch):
    async def no_budget():
        return False

    monkeypatch.setattr(cs, "budget_left", no_budget)
    monkeypatch.setattr(cs, "retrieve_chunks", _must_not_run("retrieve_chunks"))
    monkeypatch.setattr(cs, "get_chat_response", _must_not_run("get_chat_response"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(cs.run_chat(_body()))
    assert exc.value.status_code == 429


def test_meta_limit_returns_429_before_generation(cs, monkeypatch):
    async def budget():
        return True

    async def retrieve(*a, **k):
        return "some context", [], "high", "quiz"

    async def no_meta(_):
        return False

    monkeypatch.setattr(cs, "budget_left", budget)
    monkeypatch.setattr(cs, "retrieve_chunks", retrieve)
    monkeypatch.setattr(cs, "take_meta", no_meta)
    monkeypatch.setattr(cs, "get_chat_response", _must_not_run("get_chat_response"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(cs.run_chat(_body()))
    assert exc.value.status_code == 429
