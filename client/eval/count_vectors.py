"""Count the Pinecone vectors of one document. Usage: python -m eval.count_vectors <sessionId> <vectorKey>"""
import sys

from rag.vector_store import index

session_id, vector_key = sys.argv[1:3]
pages = index.list(prefix=f"{vector_key}-chunk-", namespace=session_id)
print(f"VECTORS={sum(len(page) for page in pages)}")
