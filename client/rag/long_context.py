"""Fetch a selected file's complete index text for broad study actions."""
import asyncio
import os
import tiktoken


def choose_scope_rows(rows: list[dict], token_limit: int = 30_000) -> list[dict] | None:
    """Use every content chunk when it fits, otherwise section-level summaries."""
    content = [row for row in rows if row.get("chunkType") != "summary"]
    encoding = tiktoken.get_encoding("cl100k_base")
    if sum(len(encoding.encode(row.get("text", ""))) for row in content) <= token_limit:
        return content
    summaries = [row for row in rows if row.get("chunkType") == "summary"
                 and row.get("summaryLevel") == "section"]
    if summaries and sum(len(encoding.encode(row.get("text", ""))) for row in summaries) <= token_limit:
        return summaries
    documents = [row for row in rows if row.get("summaryLevel") == "document"]
    if documents and sum(len(encoding.encode(row.get("text", ""))) for row in documents) <= token_limit:
        return documents
    summaries = summaries or documents
    if not summaries:
        return None
    # A chapter filter can exclude the document node. Keep every section in a
    # bounded, evenly allocated excerpt rather than sending an oversized prompt.
    per_section = max(1, token_limit // len(summaries))
    return [{**row, "text": encoding.decode(encoding.encode(row.get("text", ""))[:per_section])}
            for row in summaries]


async def fetch_scope_rows(session_id: str, source_keys: list[str] | None, owner: str | None,
                           chapter_key: str | None) -> list[dict]:
    """Read stored chunks by vector ID prefix (no files selected: the whole session namespace);
    enforce owner and chapter again after fetch."""
    from rag.vector_store import index
    rows = []
    for source_key in source_keys or [None]:
        prefix = {"prefix": f"{source_key}-chunk-"} if source_key else {}
        pages = await asyncio.to_thread(index.list, namespace=session_id, **prefix)
        ids = [item for page in pages for item in page]
        for start in range(0, len(ids), 100):
            response = await asyncio.to_thread(index.fetch, ids=ids[start:start + 100], namespace=session_id)
            for vector_id, vector in response.vectors.items():
                metadata = vector.metadata or {}
                if (source_key and metadata.get("sourceKey") != source_key) or (owner and metadata.get("owner") != owner):
                    continue
                if chapter_key and metadata.get("chapterKey") != chapter_key:
                    continue
                rows.append({**metadata, "vector_id": vector_id})
    return sorted(rows, key=lambda row: (row.get("sourceKey", ""), row.get("chunk_index", 0)))
