"""Offline test setup: dummy keys and no network. Live tests stay in tests/*.py."""
import os
import sys
from unittest.mock import MagicMock

import pinecone

CLIENT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CLIENT_DIR)

DUMMY_ENV = {
    "SERVICE_KEY": "test-service-key",
    "OPENAI_API_KEY": "test-openai",
    "GROQ_API_KEY": "test-groq",
    "PINECONE_API_KEY": "test-pinecone",
    "PINECONE_INDEX_NAME": "test-index",
    "UPSTASH_REDIS_REST_URL": "https://example.invalid",
    "UPSTASH_REDIS_REST_TOKEN": "test-redis",
}
os.environ.update(DUMMY_ENV)  # env vars override client/.env, so real keys are never used

# rag/vector_store.py contacts Pinecone at import time, so stub the client before any test imports it
pinecone.Pinecone = MagicMock()
