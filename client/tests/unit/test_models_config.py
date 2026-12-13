"""F29 (Groq part): helper model comes from config and is logged."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from config.settings import settings
from llm import groq_client


def _completion(text="ok"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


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
