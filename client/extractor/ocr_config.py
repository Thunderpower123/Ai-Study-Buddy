"""Locate Tesseract language data for PyMuPDF on Windows and Unix hosts."""
import os
from pathlib import Path


def tessdata_path() -> str | None:
    candidates = [os.environ.get("TESSDATA_PREFIX"),
                  r"C:\Program Files\Tesseract-OCR\tessdata",
                  r"C:\Program Files (x86)\Tesseract-OCR\tessdata"]
    for candidate in candidates:
        if candidate and (Path(candidate) / "eng.traineddata").is_file():
            return candidate
    return None
