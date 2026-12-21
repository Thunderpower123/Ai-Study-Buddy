"""Download a short-lived provider URL without logging its signature."""
from urllib.parse import urlparse

import httpx

from utils.errors import DependencyError, FileLimitError, InvalidDocumentError
from utils.file_validation import MAX_FILE_BYTES


async def download_original(url: str) -> bytes:
    parsed = urlparse(url)
    cloudinary_url = (parsed.hostname in {"api.cloudinary.com", "api-eu.cloudinary.com", "api-ap.cloudinary.com"}
                      and parsed.path.startswith("/v1_1/") and parsed.path.endswith("/raw/download"))
    r2_url = (parsed.hostname or "").endswith(".r2.cloudflarestorage.com")
    if parsed.scheme != "https" or not (cloudinary_url or r2_url):
        raise InvalidDocumentError("Invalid object storage URL")
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=120) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                data = bytearray()
                async for part in response.aiter_bytes():
                    data.extend(part)
                    if len(data) > MAX_FILE_BYTES:
                        raise FileLimitError("File exceeds the 150 MB limit")
                return bytes(data)
    except httpx.HTTPError as exc:
        # httpx errors may contain the presigned query string. Keep it out of logs.
        raise DependencyError("Object download failed") from exc
