"""F4 + F22: output-length modes and the Python -> Node mode contract."""
import asyncio
import importlib
import inspect
import pathlib
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

CLIENT = pathlib.Path(__file__).resolve().parents[2]
MESSAGE_MODEL = CLIENT.parent / "backend" / "src" / "models" / "message.models.js"

# Modes that produce long structured output and must not be cut at 1,500 tokens.
LONG = {"quiz", "summarise", "key_concepts", "study_plan", "detail", "notes"}


@pytest.fixture
def pb(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    return importlib.import_module("chatbot.prompt_builder")


def _modes_returned_by_build_prompt(pb):
    src = inspect.getsource(pb.build_prompt)
    return set(re.findall(r'^\s+mode = "(\w+)"', src, re.M))


def _node_enum():
    text = MESSAGE_MODEL.read_text(encoding="utf-8")
    block = re.search(r"mode:\s*\{[^}]*enum:\s*\[([^\]]*)\]", text).group(1)
    return set(re.findall(r'"(\w+)"', block))


# ── F4 ───────────────────────────────────────────────────────────────────────

def test_notes_is_a_long_output_mode(pb):
    from llm import openai_client

    assert "notes" in _modes_returned_by_build_prompt(pb)  # the mode name is really "notes"
    assert "notes" in openai_client.LONG_OUTPUT_MODES


@pytest.mark.parametrize("mode", sorted(LONG | {"grounded", "extended"}))
def test_max_tokens_per_mode(monkeypatch, mode):
    from llm import openai_client as oc

    resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=" ok "), finish_reason="stop")])
    create = AsyncMock(return_value=resp)
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(oc, "client", fake)

    asyncio.run(oc.get_chat_response([{"role": "user", "content": "x"}], mode=mode))
    expected = 4000 if mode in LONG else 1500
    assert create.call_args.kwargs["max_completion_tokens"] == expected


# ── F22 ──────────────────────────────────────────────────────────────────────

def test_every_mode_build_prompt_returns_is_mapped(pb):
    assert _modes_returned_by_build_prompt(pb) <= set(pb.NODE_MODE_MAP)


def test_node_modes_match_the_mongoose_enum(pb):
    assert set(pb.NODE_MODE_MAP.values()) <= _node_enum()


def test_unknown_mode_fails_loudly(pb):
    with pytest.raises(ValueError):
        pb.get_node_mode("some_new_mode")
