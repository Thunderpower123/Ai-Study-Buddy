"""C4 byte checks after direct upload; browser MIME is never trusted."""
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from utils.errors import FileLimitError, InvalidDocumentError

MAX_FILE_BYTES = 150 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024


def validate_document_bytes(data: bytes, mimetype: str) -> None:
    if not data:
        raise InvalidDocumentError("File is empty")
    if len(data) > MAX_FILE_BYTES:
        raise FileLimitError("File exceeds the 150 MB limit")
    if mimetype == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise InvalidDocumentError("PDF signature does not match file type")
    elif mimetype in (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ):
        if not data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            raise InvalidDocumentError("Office file signature does not match file type")
        required = ("ppt/presentation.xml" if "presentation" in mimetype
                    else "word/document.xml")
        try:
            with ZipFile(BytesIO(data)) as archive:
                names = set(archive.namelist())
                if required not in names:
                    raise InvalidDocumentError("Office file contents do not match file type")
                if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
                    raise FileLimitError("Office file expands beyond the safe limit")
        except BadZipFile as exc:
            raise InvalidDocumentError("Office file is not a valid ZIP archive") from exc
    elif mimetype in ("image/png", "image/jpeg"):
        if mimetype == "image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise InvalidDocumentError("PNG signature does not match file type")
        if mimetype == "image/jpeg" and not data.startswith(b"\xff\xd8\xff"):
            raise InvalidDocumentError("JPEG signature does not match file type")
    elif mimetype in ("text/plain", "text/markdown"):
        if b"\x00" in data:
            raise InvalidDocumentError("Text file contains binary data")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidDocumentError("Text file is not valid UTF-8") from exc
    else:
        raise InvalidDocumentError("Unsupported file type")
