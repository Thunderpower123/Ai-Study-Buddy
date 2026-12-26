import asyncio

import pytest

from cache import usage_limits as limits


@pytest.fixture(autouse=True)
def memory_only(monkeypatch):
    monkeypatch.setattr(limits, "redis", None)  # forces the in-memory path
    limits._memory.clear()


def test_meta_quota_blocks_and_refunds(monkeypatch):
    monkeypatch.setenv("META_PER_DAY", "1")

    async def run():
        assert await limits.take_meta("a")
        assert not await limits.take_meta("a")
        await limits.refund_meta("a")
        assert await limits.take_meta("a")
        assert await limits.take_meta("b")

    asyncio.run(run())


def test_global_budget(monkeypatch):
    monkeypatch.setenv("DAILY_TOKEN_BUDGET", "100")

    async def run():
        assert await limits.budget_left()
        await limits.record_tokens(100)
        assert not await limits.budget_left()

    asyncio.run(run())
