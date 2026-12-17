class DependencyError(Exception):
    """An upstream dependency (Pinecone, OpenAI, ...) failed.

    Distinct from "the search ran and found nothing" (F3). The message is
    generic on purpose: the underlying cause goes to the log, never to users.
    """


class EmptyDocumentError(Exception):
    """A document produced nothing searchable (no text, no chunks, no vectors).

    The message is user-facing: it is returned as the 422 reason (F23).
    """


EMPTY_DOCUMENT_REASON = (
    "No readable text found in this file. "
    "Scanned or image-only files are not supported yet."
)
