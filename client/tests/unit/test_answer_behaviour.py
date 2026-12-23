"""Study actions cite sources, refusals show none, and the assistant keeps its name."""
import asyncio
import importlib

import pytest


@pytest.mark.parametrize("meta", ["summarise", "notes", "quiz", "key_concepts", "study_plan"])
def test_study_actions_require_inline_citations(meta):
    pb = importlib.import_module("chatbot.prompt_builder")
    messages, _ = asyncio.run(pb.build_prompt("q", "[1] fact", [], resolved_meta=meta))
    system = messages[0]["content"]
    assert "[n]" in system and system.index("[n]") < system.index("NOTES:")


def _chat(monkeypatch, reply, route="rag", mode=None):
    service = importlib.import_module("chatbot.chat_service")
    schemas = importlib.import_module("schemas.query")
    sent = []

    async def nothing(*_a, **_k):
        return []

    async def routed(*_a):
        return route

    async def retrieve(*_a, **_k):
        return "[1] notes", [{"sourceKey": "k", "section": "Page 1", "citation": 1}], "low", None

    async def prompt(*_a, **_k):
        return [], "grounded"

    async def answer(messages, **_k):
        sent.extend(messages)
        return reply

    for name, value in [("get_chat_history", nothing), ("append_chat_turn", nothing),
                        ("route_message", routed), ("retrieve_chunks", retrieve),
                        ("build_prompt", prompt), ("get_chat_response", answer)]:
        monkeypatch.setattr(service, name, value)
    body = schemas.QueryRequest(question="what is your name", session_id="s", mode=mode)
    return asyncio.run(service.run_chat(body)), sent


@pytest.mark.parametrize("reply", ["I could not find that in your notes.",
                                   "From your notes:\n\nI could not find that in your notes."])
def test_refusal_lists_no_sources(monkeypatch, reply):
    result, _ = _chat(monkeypatch, reply)
    assert result.sources == []


def test_partial_answer_keeps_its_sources(monkeypatch):
    result, _ = _chat(monkeypatch, "A is 40 [1]. I could not find that in your notes.")
    assert len(result.sources) == 1


def test_general_answers_use_the_app_name(monkeypatch):
    _, sent = _chat(monkeypatch, "ok", route="general_question", mode="general")
    assert "AI Study Buddy" in sent[0]["content"]
