"""C19: repeated headers/footers and two-column reading order."""
import fitz

from extractor.pdf_extractor import extract_pdf


def _words(tag):
    return [f"{tag} line {n} explains synchronous motor behaviour" for n in range(1, 6)]


def test_repeated_header_and_footer_are_kept_once():
    doc = fitz.open()
    for n in range(1, 5):
        page = doc.new_page()
        page.insert_text((72, 30), "MNNIT Machines Notes")
        page.insert_text((72, 200), f"Unique body text of page number {n} goes here.")
        page.insert_text((280, 825), f"Page {n} of 4")
    text = extract_pdf(doc.tobytes())
    assert text.count("MNNIT Machines Notes") == 1
    assert text.count("of 4") == 1
    for n in range(1, 5):
        assert f"Unique body text of page number {n}" in text


def test_body_lines_that_repeat_mid_page_are_not_removed():
    doc = fitz.open()
    for _ in range(4):
        page = doc.new_page()
        page.insert_text((72, 300), "Repeated formula E = 4.44 f N phi")
    assert extract_pdf(doc.tobytes()).count("E = 4.44 f N phi") == 4


def test_two_columns_are_read_left_then_right():
    doc = fitz.open()
    page = doc.new_page()
    for i, line in enumerate(_words("Left")):
        page.insert_textbox(fitz.Rect(50, 100 + i * 90, 280, 180 + i * 90), line, fontsize=11)
    for i, line in enumerate(_words("Right")):
        page.insert_textbox(fitz.Rect(320, 100 + i * 90, 550, 180 + i * 90), line, fontsize=11)
    text = " ".join(extract_pdf(doc.tobytes()).split())
    assert text.index("Left line 5") < text.index("Right line 1")


def test_footer_is_removed_from_pages_that_also_have_a_table():
    doc = fitz.open()
    for n in range(1, 5):
        page = doc.new_page()
        for x in (72, 222, 372):
            page.draw_line((x, 100), (x, 220))
        for y in (100, 130, 160, 190, 220):
            page.draw_line((72, y), (372, y))
        for row in range(4):
            page.insert_text((80, 120 + row * 30), f"key{row}")
            page.insert_text((230, 120 + row * 30), f"value{row}")
        page.insert_text((280, 825), f"Page {n} of 4")
    assert extract_pdf(doc.tobytes()).count("of 4") == 1
