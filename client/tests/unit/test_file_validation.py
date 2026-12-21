"""C2/C4: object bytes are checked after direct upload, before extraction."""
from io import BytesIO
from zipfile import ZipFile

import pytest

from utils.errors import InvalidDocumentError
from utils.file_validation import validate_document_bytes
from utils.object_download import download_original


def test_pdf_mime_does_not_trust_non_pdf_bytes():
    with pytest.raises(InvalidDocumentError, match="signature"):
        validate_document_bytes(b"not a pdf", "application/pdf")


def test_office_magic_and_contents_both_match():
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
    data = stream.getvalue()
    validate_document_bytes(data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    with pytest.raises(InvalidDocumentError, match="contents"):
        validate_document_bytes(data, "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    with pytest.raises(InvalidDocumentError, match="signature"):
        validate_document_bytes(b"prefix" + data, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def test_binary_data_is_not_text():
    with pytest.raises(InvalidDocumentError, match="binary"):
        validate_document_bytes(b"hello\x00world", "text/plain")


@pytest.mark.asyncio
async def test_download_rejects_non_storage_url_before_network():
    with pytest.raises(InvalidDocumentError, match="URL"):
        await download_original("http://127.0.0.1/private")
