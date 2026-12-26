"""C29: validate Node-produced requests against the real Python models."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from schemas.query import QueryRequest, QueryResponse
from schemas.ingest import IngestRequest, IngestResponse
from schemas.delete import DeleteDocumentRequest, DeleteNamespaceRequest
data = json.load(sys.stdin)
QueryRequest.model_validate(data["query"])
IngestRequest.model_validate(data["ingest"])
DeleteDocumentRequest.model_validate(data["delete"])
DeleteNamespaceRequest.model_validate(data["namespace"])
print(json.dumps({
    "query": QueryResponse(success=True, answer="Contract answer", mode="grounded", sources=[], confidence="low").model_dump(),
    "ingest": IngestResponse(success=True, chunks_stored=2, page_count=1).model_dump(),
}))
