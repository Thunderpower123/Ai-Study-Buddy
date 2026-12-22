import fitz

from extractor.layout_elements import elements_from_text, extract_document_elements


def test_layout_elements_keep_page_type_and_formula():
    text = ("--- Page 2 ---\nSYNCHRONOUS MOTORS\n"
            "| Term | Value |\n| --- | --- |\n| Poles | 4 |\n"
            "P = (Vt Ef / Xs) sinδ (per phase)\n"
            "Figure 2: Motor phasor diagram")
    rows = elements_from_text(text)
    assert [(row["type"], row["page"]) for row in rows] == [
        ("heading", 2), ("table", 2), ("formula", 2), ("figure_caption", 2)]
    assert "| Poles | 4 |" in rows[1]["text"]
    assert "sinδ" in rows[2]["text"]


def test_pdf_element_extraction_keeps_original_page_numbers():
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "CHAPTER ONE")
    pdf.new_page().insert_text((72, 72), "Power P = 2 kW")
    rows = extract_document_elements(pdf.tobytes(), "application/pdf")
    assert any(row["type"] == "heading" and row["page"] == 1 for row in rows)
    assert any(row["type"] == "formula" and row["page"] == 2 for row in rows)
