"""C8: seed vectors survive a restart and change key with the model or seeds."""
import asyncio

from cache import seed_store as ss


def test_key_changes_with_model_and_seeds():
    base = ss.seed_key("m1", ["a", "b"])
    assert base != ss.seed_key("m2", ["a", "b"])
    assert base != ss.seed_key("m1", ["a", "c"])


def test_round_trip(monkeypatch):
    store = {}

    class Fake:
        def get(self, key):
            return store.get(key)

        def set(self, key, value):
            store[key] = value

    monkeypatch.setattr(ss, "redis", Fake())

    async def run():
        assert await ss.load_vectors("k", 2) is None
        await ss.save_vectors("k", [[1.0, 0.5], [0.0, -1.0]])
        assert await ss.load_vectors("k", 2) == [[1.0, 0.5], [0.0, -1.0]]

    asyncio.run(run())
