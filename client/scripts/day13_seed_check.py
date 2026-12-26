"""Run twice in fresh processes to verify Redis-backed intent seed reuse."""
import asyncio
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chatbot import intent_detector as intent
from fastapi.testclient import TestClient
from main import app
calls = 0
original = intent.get_embedding
async def counted(seed):
    global calls
    calls += 1
    return await original(seed)
intent.get_embedding = counted
asyncio.run(intent.warmup_intent_cache())
response = TestClient(app).get("/ready")
result = {"ready": response.status_code, "seed_embedding_calls": calls}
print("DAY13_SEEDS=" + json.dumps(result))
if response.status_code != 200: raise SystemExit(1)
