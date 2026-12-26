"""F14: only transient errors are retried."""
import asyncio

import pytest

from utils.retry import async_retry


class Failure(Exception):
    def __init__(self, status_code, code=None):
        self.status_code, self.code = status_code, code


def attempts(error):
    calls = []

    @async_retry(retries=3, delay=0)
    async def call():
        calls.append(1)
        raise error

    with pytest.raises(type(error)):
        asyncio.run(call())
    return len(calls)


@pytest.mark.parametrize("error", [Failure(400), Failure(401), Failure(429, "insufficient_quota"), ValueError()])
def test_permanent_errors_are_tried_once(error):
    assert attempts(error) == 1


@pytest.mark.parametrize("error", [Failure(429), Failure(503), TimeoutError()])
def test_transient_errors_are_retried(error):
    assert attempts(error) == 3
