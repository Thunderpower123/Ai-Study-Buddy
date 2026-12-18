"""Eval-only Groq wrapper: temperature 0, reply cache and rotation over several API keys.

Keys come from client/.env: GROQ_API_KEY plus GROQ_API_KEY_1, GROQ_API_KEY_2, ...
Values are never printed or logged. No app code is changed.
"""
import asyncio
import atexit
import hashlib
import json
import os
import re
from types import SimpleNamespace

from eval.common import EVAL_DIR, LOCAL_DIR, read_json, write_json

CACHE_FILE = LOCAL_DIR / "groq_cache.json"


class GroqQuotaExhausted(BaseException):
    """BaseException on purpose: the app's `except Exception` would swallow it and quietly skip
    the rewrite/expansion step, which would corrupt the scores."""


def load_keys():
    from dotenv import dotenv_values

    values = {**dotenv_values(EVAL_DIR.parent / ".env"), **os.environ}
    numbered = sorted((n for n in values if re.fullmatch(r"GROQ_API_KEY_\d+", n)),
                      key=lambda n: int(n.rsplit("_", 1)[1]))
    keys = []
    for name in ["GROQ_API_KEY", *numbered]:
        key = (values.get(name) or "").strip()
        if key and key not in keys:
            keys.append(key)
    return keys


def make_create(clients, rate_limit_error, cache, save, wait=10.0, use_cache=True):
    # use_cache=False: every call goes to the provider; the cache is neither read nor written,
    # so an uncached pass measures real run-to-run variance and leaves the saved replies intact.
    dead, current = set(), [0]
    stats = {"cached": 0, "live": 0, "empty": 0}

    async def attempt(i, args, kwargs):
        for _ in range(3):
            try:
                return await clients[i].chat.completions.create(*args, **kwargs)
            except rate_limit_error as exc:
                if "per day" in str(exc):  # daily quota gone: skip this key for the rest of the run
                    dead.add(i)
                    return None
                await asyncio.sleep(wait)  # per-minute limit: wait, then move on if it persists
        return None

    async def create(*args, **kwargs):
        kwargs["temperature"] = 0
        fingerprint = hashlib.sha256(json.dumps(
            {"m": kwargs.get("model"), "x": kwargs.get("messages"), "e": kwargs.get("extra_body")},
            sort_keys=True).encode()).hexdigest()
        if use_cache and fingerprint in cache:
            stats["cached"] += 1
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=cache[fingerprint]))])
        order = [(current[0] + k) % len(clients) for k in range(len(clients))]
        for i in order:
            if i in dead:
                continue
            res = await attempt(i, args, kwargs)
            if res is not None:
                current[0] = i
                stats["live"] += 1
                text = (res.choices[0].message.content or "").strip()
                if not text:
                    stats["empty"] += 1  # reasoning models can return empty text; never cache it
                if text and use_cache:
                    cache[fingerprint] = text
                    save(cache)
                return res
        raise GroqQuotaExhausted(
            f"All {len(clients)} Groq keys are out of quota. Saved replies are kept; rerun later to resume.")

    create.stats, create.dead, create.total = stats, dead, len(clients)
    return create


def install(groq_client_module, use_cache=True):
    import groq

    keys = load_keys()
    if not keys:
        raise SystemExit("No Groq keys found in client/.env")
    cache = read_json(CACHE_FILE) if use_cache and CACHE_FILE.exists() else {}
    create = make_create([groq.AsyncGroq(api_key=k) for k in keys], groq.RateLimitError, cache,
                         lambda c: write_json(CACHE_FILE, c), use_cache=use_cache)
    groq_client_module.client.chat.completions.create = create
    atexit.register(lambda: print(
        f"Groq: {create.stats['cached']} cached, {create.stats['live']} live calls, "
        f"{create.stats['empty']} empty replies, "
        f"{len(create.dead)}/{create.total} keys out of daily quota"))
