"""Greetings need no document search; broad file questions need overview retrieval."""
import asyncio
import importlib
from unittest.mock import MagicMock

import pytest


@pytest.mark.parametrize("question", ["hi", "Hello!", "hey there", "good morning"])
def test_greetings_are_recognised(question):
    from chatbot.prompt_builder import is_greeting

    assert is_greeting(question)


@pytest.mark.parametrize("question", [
    "what is this PDF about?",
    "What does the uploaded document cover?",
    "give me an overview of this file",
    "summarize this document",
])
def test_broad_file_questions_are_overviews(question):
    from chatbot.prompt_builder import is_document_overview

    assert is_document_overview(question)


def test_topic_question_is_not_a_document_overview():
    from chatbot.prompt_builder import is_document_overview

    assert not is_document_overview("What is database normalization?")


def test_greeting_skips_retrieval_and_answer_model(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    chat = importlib.import_module("chatbot.chat_service")
    seen = []

    async def history(_):
        return []

    async def forbidden(*args, **kwargs):
        raise AssertionError("Greeting must not use document search or the answer model")

    async def append(*args, **kwargs):
        seen.append((args, kwargs))

    monkeypatch.setattr(chat, "get_chat_history", history)
    monkeypatch.setattr(chat, "retrieve_chunks", forbidden)
    monkeypatch.setattr(chat, "get_chat_response", forbidden)
    monkeypatch.setattr(chat, "append_chat_turn", append)

    from schemas.query import QueryRequest
    result = asyncio.run(chat.run_chat(QueryRequest(question="Hi!", session_id="s1", owner="opaque")))
    assert result.success and "help" in result.answer.lower()
    assert result.sources == [] and result.confidence is None
    assert seen and seen[0][0][:2] == ("s1", "Hi!")


def test_document_overview_uses_broad_owner_filtered_search(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    retrieve = importlib.import_module("rag.retrieve")
    calls = []

    async def forbidden(*args, **kwargs):
        raise AssertionError("Overview must skip semantic intent, rewrite, and Groq expansion")

    async def embedding(_):
        return [1.0, 0.0]

    async def search(*args, **kwargs):
        calls.append(kwargs)
        return [{"text": "The project helps students study their notes.", "sourceKey": "source-1",
                 "chunk_index": 0, "score": 0.2, "vector": [1.0, 0.0]}]

    monkeypatch.setattr(retrieve, "detect_meta_command", forbidden)
    monkeypatch.setattr(retrieve, "rewrite_query", forbidden)
    monkeypatch.setattr(retrieve, "expand_query", forbidden)
    monkeypatch.setattr(retrieve, "get_embedding", embedding)
    monkeypatch.setattr(retrieve, "search_vectors", search)
    monkeypatch.setattr(retrieve, "mmr_select", lambda _q, rows, top_k: [dict(rows[0], relevance=0.2)])

    context, sources, _, meta = asyncio.run(retrieve.retrieve_chunks(
        "what is this PDF about?", "s1", owner="opaque"
    ))
    assert meta == "summarise" and "helps students" in context
    assert sources[0]["sourceKey"] == "source-1"
    assert calls and all(call["owner"] == "opaque" and call["score_threshold"] == 0.0 for call in calls)


def test_named_presentation_summary_is_an_overview():
    from chatbot.prompt_builder import is_document_overview
    assert is_document_overview("Summarise the motivation presentation.")


def test_topic_notes_search_content_chunks_before_top_k(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    retrieve = importlib.import_module("rag.retrieve")
    calls = []
    async def meta(_):
        return "notes"
    async def embedding(_):
        return [1.0, 0.0]
    async def search(*args, **kwargs):
        calls.append(kwargs)
        return [{"text": "Stepper motors rotate in steps", "sourceKey": "doc",
                 "chunk_index": 0, "score": .6, "vector": [1.0, 0.0]}]
    monkeypatch.setattr(retrieve, "detect_meta_command", meta)
    monkeypatch.setattr(retrieve, "get_embedding", embedding)
    monkeypatch.setattr(retrieve, "search_vectors", search)
    monkeypatch.setattr(retrieve, "mmr_select", lambda _q, rows, top_k: [dict(rows[0], relevance=.6)])
    asyncio.run(retrieve.retrieve_chunks("Make notes on stepper motors.", "s1", owner="owner"))
    assert calls and all(call.get("content_only") is True for call in calls)


def test_meta_selection_keeps_topical_notes_and_summary_head(monkeypatch):
    import pinecone
    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    from rag.retrieve import preserve_meta_coverage
    rows = [{"sourceKey": "doc", "chunk_index": n, "text": f"Part {n}", "score": 1-n/100}
            for n in range(20)]
    selected = rows[:2] + rows[5:18]
    notes = preserve_meta_coverage("notes", selected, rows, 15)
    summary = preserve_meta_coverage("summarise", selected, rows, 15)
    assert 18 in [row["chunk_index"] for row in notes]
    assert 3 in [row["chunk_index"] for row in summary]
    assert len(summary) <= 15
