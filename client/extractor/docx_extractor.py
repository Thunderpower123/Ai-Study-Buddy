from docx import Document
from io import BytesIO
from utils.logging import get_logger

logger = get_logger(__name__)


def extract_docx(file_bytes: bytes) -> str:
    """
    Extracts text from a DOCX file (bytes).

    - Loads document from memory
    - Extracts all non-empty paragraphs
    - Joins with newline characters

    NOTE:
    DOCX usually preserves symbols better than PDFs.
    """

    try:
        document = Document(BytesIO(file_bytes))

        paragraphs = []

        for block in document.iter_inner_content():
            if hasattr(block, "rows"):
                rows = [[cell.text.replace("\n", " ").replace("|", "\\|").strip()
                         for cell in row.cells] for row in block.rows]
                if rows:
                    paragraphs.append("| " + " | ".join(rows[0]) + " |")
                    paragraphs.append("| " + " | ".join(["---"] * len(rows[0])) + " |")
                    paragraphs.extend("| " + " | ".join(row) + " |" for row in rows[1:])
            else:
                text = block.text.strip()
                if text:
                    paragraphs.append(text)

        if not paragraphs:
            logger.warning("DOCX extraction completed but no text found.")
            return ""

        return "\n".join(paragraphs)

    except Exception as e:
        logger.error(f"Error extracting DOCX: {e}")
        return ""
