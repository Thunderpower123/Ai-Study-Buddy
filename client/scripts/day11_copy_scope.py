"""Clone only the provided eval document into a disposable owned namespace, without re-embedding."""
import json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rag.vector_store import index
namespace, owner, target_key = sys.argv[1:]
pages=index.list(namespace="eval-c13-baseline",prefix="eval-mach-chunk-")
ids=[value for page in pages for value in page]
count=0; summary=None
for start in range(0,len(ids),100):
    response=index.fetch(ids=ids[start:start+100],namespace="eval-c13-baseline")
    vectors=[]
    for vector in response.vectors.values():
        metadata=dict(vector.metadata or {})
        assert metadata.get("owner")=="eval" and metadata.get("sourceKey")=="eval-mach"
        metadata.update(owner=owner,sourceKey=target_key)
        if metadata.get("summaryLevel")=="document": summary=metadata.get("text")
        vectors.append({"id":f"{target_key}-chunk-{int(metadata['chunk_index'])}","values":list(vector.values),"metadata":metadata})
    index.upsert(vectors=vectors,namespace=namespace); count+=len(vectors)
assert count and summary
print(json.dumps({"vectors":count,"summary":summary}))
