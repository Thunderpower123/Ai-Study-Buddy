"""Eval harness: the Groq wrapper can run uncached (to measure real run-to-run variance) and counts empty replies."""
import asyncio
from types import SimpleNamespace

from eval.groq_pool import make_create


class _RateLimit(Exception):
    pass


def _client(replies):
    """Fake AsyncGroq client: returns the next reply each call, records every call."""
    calls = []

    async def create(*args, **kwargs):
        calls.append(kwargs)
        text = replies[len(calls) - 1]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, calls


def _ask(create):
    return asyncio.run(create(model="m", messages=[{"role": "user", "content": "q"}]))


def test_default_still_caches_identical_calls():
    client, calls = _client(["first", "second"])
    cache, saved = {}, []
    create = make_create([client], _RateLimit, cache, saved.append)
    a, b = _ask(create), _ask(create)
    assert a.choices[0].message.content == b.choices[0].message.content == "first"
    assert len(calls) == 1
    assert create.stats["cached"] == 1 and create.stats["live"] == 1


def test_no_cache_calls_the_provider_every_time_and_leaves_the_cache_alone():
    client, calls = _client(["first", "second"])
    cache, saved = {"old": "kept"}, []
    create = make_create([client], _RateLimit, cache, saved.append, use_cache=False)
    a, b = _ask(create), _ask(create)
    assert [a.choices[0].message.content, b.choices[0].message.content] == ["first", "second"]
    assert len(calls) == 2
    assert create.stats["cached"] == 0 and create.stats["live"] == 2
    assert cache == {"old": "kept"} and saved == []  # uncached runs never touch the saved replies


def test_no_cache_ignores_an_existing_cached_reply():
    client, calls = _client(["fresh"])
    fp_cache = {}
    create = make_create([client], _RateLimit, fp_cache, lambda c: None)
    _ask(create)  # populates the cache with "fresh"
    client2, calls2 = _client(["new"])
    uncached = make_create([client2], _RateLimit, dict(fp_cache), lambda c: None, use_cache=False)
    assert _ask(uncached).choices[0].message.content == "new"
    assert len(calls2) == 1


def test_empty_replies_are_counted_and_never_cached():
    client, _ = _client(["", "answer"])
    cache = {}
    create = make_create([client], _RateLimit, cache, lambda c: None)
    _ask(create)
    assert create.stats["empty"] == 1
    assert cache == {}
