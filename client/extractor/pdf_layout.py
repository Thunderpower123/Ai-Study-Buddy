"""C19 layout helpers: repeated header/footer removal and two-column reading order."""
import math
import re
from collections import Counter

_MARGIN = 0.08          # top/bottom share of the page where headers and footers live
_EDGE_LINES = 3         # only the first/last lines of a page's text may be removed
_MIN_COLUMN_CHARS = 150  # short side-by-side labels are not treated as columns


def _normalise(line: str) -> str:
    return re.sub(r"\d+", "#", " ".join(line.split()))


def repeated_margin_lines(doc) -> set[str]:
    """Lines found in the page margins on at least 60% of pages (needs 3+ pages)."""
    if doc.page_count < 3:
        return set()
    seen = Counter()
    for page in doc:
        height = page.rect.height
        found = set()
        for block in page.get_text("blocks"):
            if block[3] <= height * _MARGIN or block[1] >= height * (1 - _MARGIN):
                found.update(_normalise(line) for line in block[4].splitlines() if line.strip())
        seen.update(found)
    needed = max(3, math.ceil(doc.page_count * 0.6))
    return {line for line, count in seen.items() if count >= needed}


def strip_repeated(text: str, repeated: set[str], kept: set[str]) -> str:
    """Drop repeated margin lines, keeping the first occurrence so it stays searchable."""
    lines = text.split("\n")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    edges = set(filled[:_EDGE_LINES] + filled[-_EDGE_LINES:])
    out = []
    for i, line in enumerate(lines):
        key = _normalise(line)
        if i in edges and key in repeated:
            if key in kept:
                continue
            kept.add(key)
        out.append(line)
    return "\n".join(out).strip()


def column_text(page) -> str | None:
    """Text in left-then-right order for a two-column page, otherwise None."""
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    middle = page.rect.width / 2
    left = [b for b in blocks if b[2] <= middle]
    right = [b for b in blocks if b[0] >= middle]
    if min(len(left), len(right)) < 2:
        return None
    if min(sum(len(b[4]) for b in side) for side in (left, right)) < _MIN_COLUMN_CHARS:
        return None
    if min(b[3] for b in (max(left, key=lambda b: b[3]), max(right, key=lambda b: b[3]))) <= \
            max(min(b[1] for b in left), min(b[1] for b in right)):
        return None  # the two sides do not overlap vertically

    spanning = sorted((b for b in blocks if b[0] < middle < b[2]), key=lambda b: b[1])
    ordered, top = [], float("-inf")
    # Full-width blocks (titles, wide paragraphs) split the page into bands.
    for divider in spanning + [None]:
        bottom = divider[1] if divider else float("inf")
        for side in (left, right):
            ordered += sorted((b for b in side if top <= b[1] < bottom), key=lambda b: b[1])
        if divider:
            ordered.append(divider)
            top = divider[1]
    return "\n".join(b[4].strip() for b in ordered)
