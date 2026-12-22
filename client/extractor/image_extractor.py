"""OCR for a single uploaded PNG or JPEG page."""
import fitz
from utils.errors import DependencyError
from extractor.ocr_config import tessdata_path


def extract_image(file_bytes: bytes, mimetype: str) -> str:
    filetype = "png" if mimetype == "image/png" else "jpeg"
    try:
        with fitz.open(stream=file_bytes, filetype=filetype) as image:
            pdf_bytes = image.convert_to_pdf()
        with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
            page = pdf[0]
            ocr = page.get_textpage_ocr(language="eng", dpi=200, full=True,
                                        tessdata=tessdata_path())
            text = page.get_text(textpage=ocr).strip()
            return f"--- Page 1 ---\n{text}" if text else ""
    except Exception as exc:
        raise DependencyError("OCR unavailable; install Tesseract for image uploads") from exc
