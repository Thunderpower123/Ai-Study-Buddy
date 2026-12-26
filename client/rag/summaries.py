"""Two-level ingest summaries for section and whole-document retrieval."""
import asyncio
import re
from collections import OrderedDict
from typing import Awaitable, Callable

from config.settings import settings
from llm.openai_client import background_client as client


async def summarize_text(text: str, label: str) -> str:
    """Summarize in full sentences. A reply cut off by the token cap is retried shorter."""
    for limit in ("Keep it under 350 words.", "Keep it under 200 words."):
        response = await client.chat.completions.create(
            model=settings.OPENAI_CHAT_MODEL, reasoning_effort="none",
            max_completion_tokens=800,
            messages=[
                {"role": "system", "content": "Summarize study notes faithfully. Preserve key topics, definitions, formulas and caveats. Do not invent facts. Return only the summary. " + limit},
                {"role": "user", "content": f"Summarize {label}:\n\n{text}"},
            ],
        )
        choice = response.choices[0]
        summary = (choice.message.content or "").strip()
        if choice.finish_reason != "length":
            return summary
    # Still cut off: drop the unfinished tail rather than store half a sentence.
    ends = [match.end() for match in re.finditer(r"[.!?](?=\s|$)", summary)]
    return summary[:ends[-1]] if ends else summary


async def build_summary_tree(
    chunks: list[dict], filename: str,
    summarize: Callable[[str, str], Awaitable[str]] = summarize_text,
) -> tuple[list[dict], str]:
    """Summarize each section, then summarize those summaries into one document node."""
    sections: OrderedDict[str, list[dict]] = OrderedDict()
    for chunk in chunks:
        section = chunk.get("sectionPath") or f"Page {chunk.get('pageStart', 1)}"
        sections.setdefault(section, []).append(chunk)
    semaphore = asyncio.Semaphore(4)

    async def one_section(section: str, members: list[dict]) -> dict:
        # Distribute the input budget across the section so later pages contribute.
        stride = max(1, (len(members) + 39) // 40)
        source = "\n\n".join(member["text"][:1200] for member in members[::stride])
        async with semaphore:
            summary = await summarize(source, section)
        if not summary:
            raise ValueError(f"Empty summary for {section}")
        pages = [member.get("pageStart") for member in members if member.get("pageStart") is not None]
        row = {"text": f"{filename} › {section}\n\n{summary}", "chunkType": "summary",
               "summaryLevel": "section", "sectionPath": section}
        if pages:
            row.update(pageStart=min(pages), pageEnd=max(pages))
        chapter_keys = {member.get("chapterKey") for member in members if member.get("chapterKey")}
        if len(chapter_keys) == 1:
            row["chapterKey"] = chapter_keys.pop()
        return row

    rows = await asyncio.gather(*(one_section(section, members)
                                  for section, members in sections.items()))
    document_summary = await summarize(
        "\n\n".join(f"{row['sectionPath']}: {row['text'].split(chr(10)+chr(10),1)[-1]}" for row in rows), filename
    )
    if not document_summary:
        raise ValueError("Empty document summary")
    return rows, document_summary
