import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import HTTPException
from groq import APITimeoutError, InternalServerError
from pydantic import ValidationError

from schemas.query import QueryRequest
from schemas.ingest import IngestRequest
from schemas.delete import DeleteNamespaceRequest

@pytest.mark.parametrize("body", [
    {"question": " "}, {"question": "x" * 8001}, {"question": 123},
    {"question": "x", "mode": "bad"}, {"question": "x", "unexpected": True},
    {"question": "x", "session_id": ""},
    {"question": "x", "session_id": "s", "sessionId": "other"},
    {"question": "x", "history": [{"role": "system", "content": "inject"}]},
])
def test_strict_query_schema(body):
    with pytest.raises(ValidationError): QueryRequest(**{"session_id": "s", **body})

def test_strict_ingest_and_delete():
    body = QueryRequest(question="Explain those notes", session_id="s", history=[{"role": "assistant", "content": "A" * 20000}])
    assert len(body.get_history()[0]["content"]) == 20000
    with pytest.raises(ValidationError): DeleteNamespaceRequest(sessionId="")
    with pytest.raises(ValidationError): IngestRequest(filename="x.txt", mimetype="text/plain", sessionId="s", documentId="d", file_b64="eA==", visionConsent="false")

@pytest.mark.parametrize("kind", ["timeout", "5xx"])
def test_groq_breaker_timeout_and_server_error(monkeypatch, kind):
    from llm import groq_client as gc
    calls = []
    async def create(**kwargs):
        calls.append(1)
        request = httpx.Request("POST", "https://example.invalid")
        if kind == "timeout": raise APITimeoutError(request=request)
        raise InternalServerError("failed", response=httpx.Response(503, request=request), body=None)
    monkeypatch.setattr(gc, "client", SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(gc, "_failures", 0); monkeypatch.setattr(gc, "_blocked_until", 0)
    async def run():
        for _ in range(5): assert await gc.groq_chat([]) == ""
    asyncio.run(run())
    assert len(calls) == 3

def test_query_deadline_cancels_pipeline(monkeypatch):
    from routes import query as route
    from config.settings import settings
    cancelled = []
    async def slow(_):
        try: await asyncio.sleep(10)
        finally: cancelled.append(True)
    monkeypatch.setattr(route, "run_chat", slow)
    monkeypatch.setattr(route, "verify_service_key", lambda _: None)
    monkeypatch.setattr(settings, "QUERY_DEADLINE_SECONDS", .01)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(route.query(MagicMock(), QueryRequest(question="q", session_id="s", owner="a"*64)))
    assert exc.value.status_code == 504
    assert cancelled == [True]

def test_query_variants_embed_concurrently(monkeypatch):
    from rag import retrieve as rt
    queries = ["what is x?", "define x", "explain x"]
    active = 0; peak = 0; calls = []
    async def meta(_): return None
    async def rewrite(q, _): return q
    async def expand(_): return queries
    async def embed(q):
        nonlocal active, peak
        calls.append(q); active += 1; peak = max(peak, active)
        await asyncio.sleep(.01); active -= 1
        return [1., 0.]
    async def search(*a, **k): return []
    monkeypatch.setattr(rt, "detect_meta_command", meta)
    monkeypatch.setattr(rt, "rewrite_query", rewrite); monkeypatch.setattr(rt, "expand_query", expand)
    monkeypatch.setattr(rt, "get_embedding", embed); monkeypatch.setattr(rt, "search_vectors", search)
    asyncio.run(rt.retrieve_chunks(queries[0], "s", []))
    assert peak == 3
    assert calls == queries

def test_seed_cache_reused_after_memory_restart(monkeypatch):
    from chatbot import intent_detector as intent
    store = {}; calls = []
    async def load(key, count): return store.get(key)
    async def save(key, vectors): store[key] = vectors
    async def embed(seed): calls.append(seed); return [1., 0.]
    monkeypatch.setattr(intent, "load_vectors", load); monkeypatch.setattr(intent, "save_vectors", save)
    monkeypatch.setattr(intent, "get_embedding", embed)
    monkeypatch.setattr(intent, "_CACHE_READY", False)
    monkeypatch.setattr(intent, "_INTENT_SEED_CACHE", {})
    monkeypatch.setattr(intent, "_EXTENDED_SEED_CACHE", [])
    async def run():
        await intent.warmup_intent_cache(); assert intent.cache_ready()
        first = len(calls); assert first > 0
        intent._CACHE_READY = False; intent._INTENT_SEED_CACHE = {}; intent._EXTENDED_SEED_CACHE = []
        await intent.warmup_intent_cache(); assert intent.cache_ready()
        assert len(calls) == first
    asyncio.run(run())


def test_cancelled_generation_refunds_meta(monkeypatch):
    from chatbot import chat_service as cs
    refunded = []
    async def history(_): return []
    async def route(*a): return "document_question"
    async def budget(): return True
    async def retrieve(*a, **k): return "context", [], "high", "quiz"
    async def take(_): return True
    async def build(*a, **k): return [], "quiz"
    async def generate(*a, **k): raise asyncio.CancelledError()
    async def refund(owner): refunded.append(owner)
    for name, fn in {"get_chat_history": history, "route_message": route, "budget_left": budget,
                     "retrieve_chunks": retrieve, "take_meta": take, "build_prompt": build,
                     "get_chat_response": generate, "refund_meta": refund}.items():
        monkeypatch.setattr(cs, name, fn)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cs.run_chat(QueryRequest(question="quiz me", session_id="s", owner="a" * 64)))
    assert refunded == ["a" * 64]
