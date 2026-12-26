"""F29: model names come from config."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from config.settings import settings
from llm import groq_client, openai_client


def _completion(text="ok"):
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text))])


def test_groq_model_from_config_and_logged(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_MODEL", "groq-x")
    create = AsyncMock(return_value=_completion(" hi "))
    monkeypatch.setattr(groq_client.client.chat.completions, "create", create)
    logs = []
    monkeypatch.setattr(groq_client.logger, "info", lambda msg, *a, **k: logs.append(msg))
    assert asyncio.run(groq_client.groq_chat([{"role": "user", "content": "q"}])) == "hi"
    assert create.await_args.kwargs["model"] == "groq-x"
    assert any("groq-x" in m for m in logs)


def test_default_groq_model_is_not_the_retired_one():
    assert type(settings).model_fields["GROQ_MODEL"].default != "llama-3.1-8b-instant"


def test_openai_models_from_config(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_CHAT_MODEL", "chat-x")
    monkeypatch.setattr(settings, "OPENAI_EMBEDDING_MODEL", "embed-x")
    chat = AsyncMock(return_value=_completion())
    embed = AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(embedding=[0.1])]))
    monkeypatch.setattr(openai_client.client.chat.completions, "create", chat)
    monkeypatch.setattr(openai_client.client.embeddings, "create", embed)
    asyncio.run(openai_client.get_chat_response([{"role": "user", "content": "q"}]))
    asyncio.run(openai_client.get_embedding("a"))
    asyncio.run(openai_client.get_embeddings_batch(["a"]))
    assert chat.await_args.kwargs["model"] == "chat-x"
    assert [c.kwargs["model"] for c in embed.await_args_list] == ["embed-x", "embed-x"]
