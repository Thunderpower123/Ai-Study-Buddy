"""F7 live check against the real Upstash Redis (not collected by pytest).

Run from client/:  venv\\Scripts\\python tests\\smoke_redis_history.py
Uses a throwaway key and deletes it. Prints results only, never settings.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cache import redis_client as rc  # noqa: E402


async def main():
    sid = "smoke-f7-test"
    key = rc._build_key(sid)
    rc.redis.delete(key)
    try:
        await asyncio.gather(rc.append_chat_turn(sid, "q1", "a1"), rc.append_chat_turn(sid, "q2", "a2"))
        history = await rc.get_chat_history(sid)
        ttl = rc.redis.ttl(key)
        print("messages stored:", len(history), "(expect 4)")
        print("contents:", [m["content"] for m in history])
        print("ttl seconds:", ttl, "(expect 3500-3600)")
        for i in range(12):
            await rc.append_chat_turn(sid, f"x{i}", f"y{i}")
        print("after 12 more turns:", len(await rc.get_chat_history(sid)), "(expect 20)")
    finally:
        rc.redis.delete(key)


asyncio.run(main())
