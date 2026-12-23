import asyncio
import re
from typing import List, Dict

from pinecone import Pinecone

from config.settings import settings
from utils.logging import get_logger
from utils.errors import DependencyError

logger = get_logger(__name__)

# Initialize Pinecone client + index
pc = Pinecone(api_key=settings.PINECONE_API_KEY)
index = pc.Index(settings.PINECONE_INDEX_NAME)

# Score threshold for normal queries.
# Meta-command sweeping queries (broad semantic queries like "main topics overview")
# intentionally score lower — they are passed with threshold=0.0 from retrieve.py.
DEFAULT_SCORE_THRESHOLD = 0.5

_LOCATION = re.compile(r"--- (Page|Slide) (\d+) ---")


def _chunk_locations(chunks: List[str]) -> List[Dict]:
    """Carry page/slide markers across chunks cut inside a page."""
    locations = []
    current_kind, current_number = None, None
    for chunk in chunks:
        markers = list(_LOCATION.finditer(chunk))
        first = markers[0] if markers else None
        if first and (current_number is None or chunk[:first.start()].strip() == ""):
            start = int(first.group(2))
            kind = first.group(1)
        else:
            start = current_number
            kind = current_kind
        if markers:
            current_kind, current_number = markers[-1].group(1), int(markers[-1].group(2))
        location = {"chunkType": "text", "sectionPath": f"{kind} {start}" if start else ""}
        if start is not None:
            location["pageStart"] = start
            location["pageEnd"] = current_number if current_kind == kind else start
        locations.append(location)
    return locations


def _build_vector(
    document_id: str,
    session_id: str,
    filename: str,
    chunk_text: str,
    vector: List[float],
    i: int,
    location: Dict | None = None,
    owner: str | None = None,
) -> Dict:
    """
    Builds a single Pinecone vector payload.

    The opaque document key is stored for server-side citation resolution.
    Filenames and MongoDB identifiers never enter Pinecone metadata.
    """
    return {
        "id": f"{document_id}-chunk-{i}",
        "values": vector,
        "metadata": {
            "text": chunk_text,
            "sourceKey": document_id,
            "chunk_index": i,
            "schemaVersion": 2,
            **(location or {"chunkType": "text", "sectionPath": ""}),
            **({"owner": owner} if owner else {}),
        }
    }


async def upsert_vectors(
    session_id: str,
    document_id: str,
    filename: str,
    chunks: List[str],
    vectors: List[List[float]],
    owner: str | None = None,
    locations: List[Dict] | None = None,
) -> int:
    """
    Upserts vectors into Pinecone in batches of 100.
    Returns total vectors upserted.
    """
    try:
        if not chunks or not vectors:
            logger.warning("No chunks or vectors provided for upsert.")
            return 0

        if len(chunks) != len(vectors):
            raise ValueError("Chunks and vectors length mismatch.")

        batch_size = 100
        total = len(vectors)
        upserted = 0
        locations = locations if locations is not None else _chunk_locations(chunks)
        if len(locations) != len(chunks):
            raise ValueError("Locations/chunks length mismatch")

        for start in range(0, total, batch_size):
            end = start + batch_size
            batch = [
                _build_vector(document_id, session_id, filename, chunks[i], vectors[i], i, locations[i], owner)
                for i in range(start, min(end, total))
            ]
            logger.info(
                f"Upserting batch {start}-{min(end, total)-1} "
                f"({len(batch)} vectors) to namespace={session_id}"
            )
            await asyncio.to_thread(index.upsert, vectors=batch, namespace=session_id)
            upserted += len(batch)

        logger.info(f"Upsert complete: {upserted} vectors stored.")
        return upserted

    except Exception as e:
        logger.error(f"Error during vector upsert: {e}")
        raise


async def delete_namespace(session_id: str) -> None:
    """
    Deletes the entire Pinecone namespace for a session.
    Wipes ALL vectors across ALL documents in that session.

    F9: a namespace that does not exist (a session with no documents) is already
    deleted, so it is success, which keeps session deletion retryable.
    """
    try:
        logger.info(f"Deleting Pinecone namespace: {session_id}")
        await asyncio.to_thread(index.delete, delete_all=True, namespace=session_id)
        logger.info(f"Namespace deleted: {session_id}")
    except Exception as e:
        if getattr(e, "status", None) == 404 or "not found" in str(e).lower():
            logger.info(f"Namespace {session_id} does not exist; nothing to delete")
            return
        logger.error(f"Error deleting namespace {session_id}: {e}")
        raise


async def delete_by_document(session_id: str, document_id: str) -> int:
    """
    Deletes all Pinecone vectors for a specific document using prefix-based
    ID listing. Compatible with Pinecone Starter plan (no metadata filter needed).
    """
    try:
        logger.info(f"Deleting vectors for document={document_id} in namespace={session_id}")

        all_ids = []
        prefix = f"{document_id}-chunk-"

        list_response = await asyncio.to_thread(
            index.list, prefix=prefix, namespace=session_id
        )

        for page in list_response:
            all_ids.extend(page)

        if not all_ids:
            logger.warning(f"No vectors found for document={document_id} in namespace={session_id}")
            return 0

        logger.info(f"Found {len(all_ids)} vectors to delete for document={document_id}")

        batch_size = 1000
        for start in range(0, len(all_ids), batch_size):
            batch = all_ids[start: start + batch_size]
            await asyncio.to_thread(index.delete, ids=batch, namespace=session_id)
            logger.info(f"Deleted batch {start + 1}–{start + len(batch)}")

        logger.info(f"Delete complete: {len(all_ids)} vectors removed for document={document_id}")
        return len(all_ids)

    except Exception as e:
        logger.error(f"Error deleting vectors for document={document_id}: {e}")
        raise


async def search_vectors(
    session_id: str,
    query_vector: List[float],
    top_k: int = 5,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    owner: str | None = None,
    source_keys: List[str] | None = None,
    chapter_key: str | None = None,
    content_only: bool = False,
) -> List[Dict]:
    """
    Searches Pinecone for similar vectors.

    score_threshold controls the minimum similarity score to keep a result.
    - Normal queries: 0.41 (calibrated in F28)
    - Meta-command sweeping queries: 0.0 (retrieve everything, let MMR filter)

    C1: owner is an opaque HMAC token and becomes a Pinecone metadata filter.
    The session namespace remains the primary isolation boundary.

    retrieve.py passes score_threshold=0.0 for meta-commands and detail mode,
    so broad sweeping queries ("main topics overview") still return results.
    """
    try:
        logger.info(
            f"Searching vectors in namespace={session_id} "
            f"(top_k={top_k}, score_threshold={score_threshold})"
        )

        query_args = {
            "vector": query_vector,
            "top_k": top_k,
            "include_metadata": True,
            "include_values": True,
            "namespace": session_id,
        }
        filters = []
        if owner:
            filters.append({"owner": {"$eq": owner}})
        if source_keys:
            filters.append({"sourceKey": {"$in": source_keys}})
        if chapter_key:
            filters.append({"chapterKey": {"$eq": chapter_key}})
        if content_only:
            filters.append({"chunkType": {"$ne": "summary"}})
        if filters:
            query_args["filter"] = filters[0] if len(filters) == 1 else {"$and": filters}
        response = await asyncio.to_thread(index.query, **query_args)

        results = []
        matches = response.matches

        for match in matches:
            score = match.score

            if score < score_threshold:
                continue

            metadata = match.metadata or {}
            results.append({
                "text": metadata.get("text", ""),
                "sourceKey": metadata.get("sourceKey", ""),
                "filename": metadata.get("filename", ""),  # Legacy vectors only; new writes omit it.
                "score": score,
                "chunk_index": metadata.get("chunk_index", -1),
                "pageStart": metadata.get("pageStart"),
                "pageEnd": metadata.get("pageEnd"),
                "sectionPath": metadata.get("sectionPath", ""),
                "chunkType": metadata.get("chunkType", "text"),
                "chapterKey": metadata.get("chapterKey"),
                "vector": match.values if match.values else []
            })

        logger.info(f"Search complete: {len(results)} results above threshold={score_threshold}.")
        return results

    except Exception as e:
        logger.error(f"Error during vector search: {e}")
        raise DependencyError("Vector search failed") from e  # F3: not "no matches"



