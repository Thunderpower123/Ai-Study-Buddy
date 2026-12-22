import fitz  # PyMuPDF
from utils.errors import DependencyError
from extractor.ocr_config import tessdata_path
from extractor.pdf_layout import column_text, repeated_margin_lines, strip_repeated
from utils.logging import get_logger

logger = get_logger(__name__)


def extract_pdf(file_bytes: bytes) -> str:
    """
    Extracts text from a PDF file (bytes) using PyMuPDF.

    - Reads PDF from memory (no disk I/O)
    - Extracts text page by page
    - Prefixes each page with: --- Page N ---
    - Skips empty pages
    - Joins all pages with double newlines

    Text-layer symbols are preserved as extracted. OCR may still misread symbols;
    model-based rewriting is disabled until it can be validated on equations.
    """

    try:
        # Load PDF from memory
        doc = fitz.open(stream=file_bytes, filetype="pdf")

        pages = []
        repeated, kept = repeated_margin_lines(doc), set()

        for i, page in enumerate(doc, start=1):
            text = page.get_text(sort=True).strip()
            # Strip headers/footers before tables are appended after the page text.
            before = len(text)
            seen_before = set(kept)
            text = strip_repeated(text, repeated, kept)
            added = kept - seen_before
            removed = before - len(text)
            try:
                tables = page.find_tables().tables
                # Side-by-side table cells look like columns, so only reorder table-free pages.
                if not tables:
                    columns = column_text(page)
                    if columns:
                        # Undo this page's "seen" marks so the reordered text keeps one header.
                        kept.difference_update(added)
                        text = strip_repeated(columns, repeated, kept)
                for table in tables:
                    rows = table.extract() or []
                    if rows:
                        header = [str(cell or "").replace("|", "\\|") for cell in rows[0]]
                        markdown = ["| " + " | ".join(header) + " |",
                                    "| " + " | ".join(["---"] * len(header)) + " |"]
                        markdown.extend("| " + " | ".join(str(cell or "").replace("|", "\\|") for cell in row) + " |"
                                        for row in rows[1:])
                        text += "\n" + "\n".join(markdown)
            except Exception as exc:
                logger.warning("Table extraction failed on page %s: %s", i, exc)
            if len(text) + removed < 30:
                try:
                    ocr = page.get_textpage_ocr(language="eng", dpi=200, full=True,
                                                tessdata=tessdata_path())
                    text = page.get_text(textpage=ocr).strip() or text
                except Exception as exc:
                    if not text:
                        raise DependencyError("OCR unavailable; install Tesseract for scanned PDFs") from exc

            if not text:
                continue  # skip empty pages

            page_block = f"--- Page {i} ---\n{text}"
            pages.append(page_block)

        doc.close()

        if not pages:
            logger.warning("PDF extraction completed but no text found.")
            return ""

        return "\n\n".join(pages)

    except DependencyError:
        raise
    except Exception as e:
        logger.error(f"Error extracting PDF: {e}")
        return ""
