class DependencyError(Exception):
    """An upstream dependency (Pinecone, OpenAI, ...) failed.

    Distinct from "the search ran and found nothing" (F3). The message is
    generic on purpose: the underlying cause goes to the log, never to users.
    """


class EmptyDocumentError(Exception):
    """A document produced nothing searchable (no text, no chunks, no vectors).

    The message is user-facing: it is returned as the 422 reason (F23).
    """


class PageLimitError(Exception):
    """A PDF or presentation exceeds the C4 limit of 600 pages/slides."""


class FileLimitError(Exception):
    """Original file exceeds the C4 per-file size limit."""


class InvalidDocumentError(Exception):
    """Original bytes do not match the declared document format."""


EMPTY_DOCUMENT_REASON = (
    "No readable text found in this file. "
    "Try a clearer scan or a file with a searchable text layer."
)
