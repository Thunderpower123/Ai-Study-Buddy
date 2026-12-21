"""F7: chat history is a bounded Redis list, appended atomically, and rehydrated from Node (MongoDB) after the cache expires."""
import asyncio
import importlib
import json
from unittest.mock import MagicMock

import pytest


def _slice(items, start, end):
    n = len(items)
    start = start + n if start < 0 else start
    end = end + n if end < 0 else end
    return items[max(start, 0): end + 1]


class FakeRedis:
    """Just enough of Redis lists: rpush, lrange, ltrim, expire, pipeline."""

    def __init__(self):
        self.lists, self.ttl = {}, {}

    def rpush(self, key, *values):
        self.lists.setdefault(key, []).extend(values)

    def lrange(self, key, start, end):
        return _slice(self.lists.get(key, []), start, end)

    def ltrim(self, key, start, end):
        self.lists[key] = _slice(self.lists.get(key, []), start, end)

    def expire(self, key, seconds):
        self.ttl[key] = seconds

    def pipeline(self):
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, redis):
        self.redis, self.ops = redis, []

    def __getattr__(self, name):
        def queue(*args):
            self.ops.append((name, args))
            return self
        return queue

    def exec(self):
        for name, args in self.ops:
            getattr(self.redis, name)(*args)


@pytest.fixture
def rc(monkeypatch):
    mod = importlib.import_module("cache.redis_client")
    fake = FakeRedis()
    monkeypatch.setattr(mod, "redis", fake)
    return mod, fake


def test_two_rapid_turns_are_both_kept_and_pairs_stay_together(rc):
    mod, _ = rc

    async def go():
        await asyncio.gather(
            mod.append_chat_turn("s1", "q1", "a1"),
            mod.append_chat_turn("s1", "q2", "a2"),
        )
        return await mod.get_chat_history("s1")

    history = asyncio.run(go())
    assert len(history) == 4
    assert {m["content"] for m in history} == {"q1", "a1", "q2", "a2"}
    for i in (0, 2):  # each question is immediately followed by its own answer
        assert history[i]["role"] == "user" and history[i + 1]["role"] == "assistant"
        assert history[i]["content"][1] == history[i + 1]["content"][1]


def test_history_is_trimmed_to_the_last_messages(rc):
    mod, _ = rc

    async def go():
        for i in range(15):
            await mod.append_chat_turn("s1", f"q{i}", f"a{i}")
        return await mod.get_chat_history("s1")

    history = asyncio.run(go())
    assert len(history) == mod.MAX_HISTORY_MESSAGES == 20
    assert history[0]["content"] == "q5" and history[-1]["content"] == "a14"


def test_ttl_is_refreshed_on_every_append(rc):
    mod, fake = rc
    asyncio.run(mod.append_chat_turn("s1", "q", "a"))
    assert fake.ttl[mod._build_key("s1")] == 3600


def test_rehydrated_history_is_stored_before_the_new_turn(rc):
    mod, _ = rc
    seed = [{"role": "user", "content": "old q"}, {"role": "assistant", "content": "old a"}]

    async def go():
        await mod.append_chat_turn("s1", "new q", "new a", seed=seed)
        return await mod.get_chat_history("s1")

    assert [m["content"] for m in asyncio.run(go())] == ["old q", "old a", "new q", "new a"]


def test_missing_key_and_bad_entries_are_handled(rc):
    mod, fake = rc
    assert asyncio.run(mod.get_chat_history("none")) == []
    fake.lists[mod._build_key("s1")] = [
        "not json",
        json.dumps({"role": "user", "content": "x"}),
        json.dumps({"nope": 1}),
    ]
    assert asyncio.run(mod.get_chat_history("s1")) == [{"role": "user", "content": "x"}]


def test_redis_failure_returns_empty_history(rc):
    mod, fake = rc

    def boom(*a, **k):
        raise RuntimeError("redis down")

    fake.lrange = boom
    assert asyncio.run(mod.get_chat_history("s1")) == []


# ---- chat_service: rehydrate from Node's history after the cache expired ----

@pytest.fixture
def cs(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())
    return importlib.import_module("chatbot.chat_service")


def _wire(cs, monkeypatch, redis_history):
    seen = {}

    async def history(_):
        return redis_history

    async def retrieve(question, session_id, chat_history):
        seen["history"] = chat_history
        return "ctx", [], "high", None

    async def build(*a, **k):
        return [], "grounded"

    async def answer(*a, **k):
        return "the answer"

    async def append(session_id, question, reply, seed=None):
        seen["append"] = (session_id, question, reply, seed or [])

    monkeypatch.setattr(cs, "get_chat_history", history)
    monkeypatch.setattr(cs, "retrieve_chunks", retrieve)
    monkeypatch.setattr(cs, "build_prompt", build)
    monkeypatch.setattr(cs, "get_chat_response", answer)
    monkeypatch.setattr(cs, "append_chat_turn", append)
    return seen


def _body(history):
    return MagicMock(
        get_session_id=lambda: "s1",
        get_user_profile=lambda: None,
        get_mode_hint=lambda: None,
        get_history=lambda: history,
        question="what about point 2?",
        owner=None,  # Legacy unit case; authenticated HTTP requests require a token.
    )


NODE_HISTORY = [{"role": "user", "content": "explain TCP"}, {"role": "assistant", "content": "TCP is ..."}]


def test_follow_up_after_cache_expiry_uses_node_history(cs, monkeypatch):
    seen = _wire(cs, monkeypatch, redis_history=[])
    asyncio.run(cs.run_chat(_body(NODE_HISTORY)))
    assert seen["history"] == NODE_HISTORY  # the rewriter gets context again
    assert seen["append"] == ("s1", "what about point 2?", "the answer", NODE_HISTORY)  # and Redis is re-seeded


def test_node_history_is_ignored_when_redis_has_history(cs, monkeypatch):
    cached = [{"role": "user", "content": "cached q"}]
    seen = _wire(cs, monkeypatch, redis_history=cached)
    asyncio.run(cs.run_chat(_body(NODE_HISTORY)))
    assert seen["history"] == cached
    assert seen["append"][3] == []
