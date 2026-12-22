from io import BytesIO

import fitz
from docx import Document
from pptx import Presentation
from pptx.util import Inches

from extractor.pdf_extractor import extract_pdf
from extractor.docx_extractor import extract_docx
from extractor.pptx_extractor import extract_pptx
from extractor.image_extractor import extract_image
from extractor.ocr_config import tessdata_path
from utils.file_validation import validate_document_bytes
from utils.errors import InvalidDocumentError
import pytest


def test_docx_table_keeps_header_and_values():
    document = Document()
    document.add_paragraph("Motor ratings")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Power"
    table.cell(1, 1).text = "2 kW"
    stream = BytesIO()
    document.save(stream)
    text = extract_docx(stream.getvalue())
    assert "Motor ratings" in text
    assert "| Metric | Value |" in text
    assert "| Power | 2 kW |" in text


def test_pptx_table_keeps_header_and_values():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2)).table
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Power"
    table.cell(1, 1).text = "2 kW"
    stream = BytesIO()
    presentation.save(stream)
    text = extract_pptx(stream.getvalue())
    assert "| Metric | Value |" in text
    assert "| Power | 2 kW |" in text


def test_pdf_preserves_formula_symbols():
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Power = 2 kW")
    text = extract_pdf(document.tobytes())
    assert "Power = 2 kW" in text


def test_image_mime_requires_matching_magic_bytes():
    with pytest.raises(InvalidDocumentError):
        validate_document_bytes(b"not an image", "image/png")


@pytest.mark.skipif(tessdata_path() is None, reason="Tesseract English data is not installed")
def test_scanned_pdf_and_image_ocr():
    source = fitz.open()
    page = source.new_page(width=600, height=200)
    page.insert_text((30, 90), "Synchronous motor needs AC and DC supply.", fontsize=22)
    png = page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
    scanned = fitz.open()
    scan_page = scanned.new_page(width=600, height=200)
    scan_page.insert_image(scan_page.rect, stream=png)
    assert not scan_page.get_text().strip()
    assert "Synchronous motor needs AC and DC supply" in extract_pdf(scanned.tobytes())
    assert "Synchronous motor needs AC and DC supply" in extract_image(png, "image/png")
