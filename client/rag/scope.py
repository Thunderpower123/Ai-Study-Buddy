"""Recognize chapter requests and normalize section filters."""
import re


def chapter_from_question(question: str) -> str | None:
    match = re.search(r"\b(?:chapter|unit)\s+([0-9]+)\b", question, re.I)
    return match.group(1) if match else None


def chapter_from_path(section_path: str) -> str | None:
    match = re.search(r"\b(?:chapter|unit)\s+([0-9]+)\b", section_path, re.I)
    if match:
        return match.group(1)
    match = re.match(r"\s*([0-9]+)(?:\.|\s)", section_path)
    return match.group(1) if match else None
