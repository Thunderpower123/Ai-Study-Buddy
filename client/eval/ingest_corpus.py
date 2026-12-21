"""Load the eval corpus through the real ingest pipeline and check what survived.

Run from client/:  python -m eval.ingest_corpus
"""
import asyncio
import base64
import sys

import rag.ingest
from eval.common import (CORPUS_DIR, EVAL_DIR, LOCAL_DIR, RESULTS_DIR, SESSION_ID, git_state, read_json,
                         watch_errors, write_json)
from eval.score import contains
from rag.vector_store import delete_namespace
from schemas.ingest import IngestRequest
from utils.errors import EmptyDocumentError

MIME = {
    ".pdf": "application/pdf",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


async def main():
    gold = read_json(EVAL_DIR / "gold_set.json")
    missing = [name for name in gold["docs"].values() if not (CORPUS_DIR / name).exists()]
    if missing:
        raise SystemExit(f"Missing corpus files: {missing}")

    captured = []
    original = rag.ingest.upsert_vectors

    async def keep_chunks(*args, **kwargs):
        captured.extend(kwargs["chunks"])
        return await original(*args, **kwargs)

    rag.ingest.upsert_vectors = keep_chunks
    errors = watch_errors()

    # --reset: wipe the eval namespace first (F1 shifts chunk indices, so old vectors would linger as duplicates)
    if "--reset" in sys.argv:
        try:
            await delete_namespace(SESSION_ID)
            print(f"Reset namespace {SESSION_ID}")
        except Exception as e:
            print(f"Namespace reset skipped ({type(e).__name__}); continuing")

    chunks, report = {}, {}
    for key, name in gold["docs"].items():
        captured.clear()
        errors.messages.clear()
        path = CORPUS_DIR / name
        body = IngestRequest(
            file_b64=base64.b64encode(path.read_bytes()).decode(),
            filename=name,
            mimetype=MIME[path.suffix.lower()],
            sessionId=SESSION_ID,
            documentId=f"eval-{key}",
            owner="eval",
        )
        try:
            stored = await rag.ingest.run_ingest(body)
        except EmptyDocumentError as e:
            stored = 0  # F23: a file with no text layer is rejected, not stored
            print(f"{key:6} rejected as empty: {e}")
        except Exception as e:
            raise SystemExit(f"Ingest failed for {name}: {type(e).__name__}: {e}")

        chunks[key] = list(captured)
        wanted = [(i["id"], e[1]) for i in gold["items"] if i.get("doc") == key for e in i.get("evidence", [])]
        lost = sorted({qid for qid, text in wanted if not any(contains(c, text) for c in captured)})
        report[key] = {"file": name, "chunks": stored, "evidence_total": len(wanted),
                       "evidence_found": sum(any(contains(c, t) for c in captured) for _, t in wanted),
                       "questions_with_lost_evidence": lost, "errors": len(errors.messages)}
        print(f"{key:6} chunks={stored:4}  evidence in chunks={report[key]['evidence_found']}/{len(wanted)}"
              f"  errors={len(errors.messages)}  {name[:40]}")

    write_json(LOCAL_DIR / "chunks.json", chunks)
    write_json(RESULTS_DIR / "ingestion.json", {**git_state(), "session": SESSION_ID, "docs": report})
    print("Saved eval/results/ingestion.json")


if __name__ == "__main__":
    asyncio.run(main())
