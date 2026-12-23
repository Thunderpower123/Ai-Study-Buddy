"""Chunking must never drop text, and formulas stay with their explanation."""
from extractor.chunker import chunk_elements
from extractor.layout_elements import elements_from_text


def _bodies(chunks):
    return "\n".join(c["text"].split("\n\n", 1)[-1] for c in chunks)


def test_table_values_read_by_ocr_reach_the_index():
    text = ("--- Page 4 ---\nSodium-sulphur\n200 Wh/kg\n300\u00b0C\nSodium electrolyte,\n"
            "cell\nliquid electrodes")
    body = _bodies(chunk_elements(elements_from_text(text), "scan.pdf"))
    assert "200 Wh/kg" in body and "300\u00b0C" in body


def test_heading_without_body_is_still_indexed():
    elements = [{"type": "heading", "page": 1, "text": "KEY RESULT ONE"},
                {"type": "heading", "page": 1, "text": "SECOND TOPIC"},
                {"type": "paragraph", "page": 1, "text": "Details here."},
                {"type": "heading", "page": 2, "text": "LAST LINE"}]
    body = _bodies(chunk_elements(elements, "n.pdf"))
    assert "KEY RESULT ONE" in body and "LAST LINE" in body


def test_formula_stays_with_its_explanation():
    elements = [{"type": "paragraph", "page": 2, "text": "Synchronous speed is"},
                {"type": "formula", "page": 2, "text": "Ns = 120f/P"},
                {"type": "paragraph", "page": 2, "text": "where P is the number of poles."}]
    chunks = chunk_elements(elements, "m.pdf")
    assert len(chunks) == 1 and chunks[0]["chunkType"] == "formula"


def test_formula_is_never_split_across_chunks():
    formula = "P = (Vt Ef / Xs) sin(delta) per phase"
    elements = [{"type": "paragraph", "page": 1, "text": " ".join(f"w{i}" for i in range(30))},
                {"type": "formula", "page": 1, "text": formula}]
    chunks = chunk_elements(elements, "m.pdf", max_tokens=45)
    assert sum(formula in c["text"] for c in chunks) == 1
