"""Real Redis meta/token quotas in a disposable namespace; no shared counters touched."""
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cache import usage_limits as usage

prefix = "day13-check:" + uuid.uuid4().hex + ":"
original_key = usage._key
usage._key = lambda name: prefix + original_key(name)
os.environ["META_PER_DAY"] = "2"
os.environ["DAILY_TOKEN_BUDGET"] = "10"
owner = uuid.uuid4().hex
keys = [usage._key("meta:" + owner), usage._key("tokens:global"), usage._key("tokens:" + owner)]

async def run():
    try:
        assert usage.redis.ping() == "PONG"
        assert await usage.take_meta(owner)
        assert await usage.take_meta(owner)
        assert not await usage.take_meta(owner)
        assert int(usage.redis.get(keys[0])) == 2
        await usage.refund_meta(owner)
        assert await usage.take_meta(owner)
        usage.current_owner.set(owner)
        await usage.record_tokens(6)
        assert await usage.budget_left()
        await usage.record_tokens(4)
        assert not await usage.budget_left()
        assert int(usage.redis.get(keys[1])) == 10
        assert int(usage.redis.get(keys[2])) == 10
        print("DAY13_PYTHON_QUOTAS=" + json.dumps({"meta_blocks": True, "refund_restores_capacity": True, "global_token_budget_blocks": True, "per_user_tokens_recorded": True}))
    finally:
        usage.redis.delete(*keys)
asyncio.run(run())
