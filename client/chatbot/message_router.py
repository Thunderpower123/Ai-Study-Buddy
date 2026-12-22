"""Low-cost routing before retrieval. Ambiguous prompts use Groq with a safe fallback."""
import re
from llm.groq_client import groq_chat

ROUTES = {"greeting", "file_status", "document_overview", "document_question", "general_question", "study_action"}


def local_route(question: str, mode: str | None = None) -> str | None:
    text = question.strip().lower()
    if re.fullmatch(r"(?:hi|hello|hey|good (?:morning|afternoon|evening))[!.\s]*", text):
        return "greeting"
    if re.search(r"\b(?:upload|uploaded|files?|documents?|pdfs?|attachments?)\b", text) and re.search(
        r"\b(?:have|has|did|which|what|many|status|ready|processed|there|list)\b", text
    ) and not re.search(r"\b(?:summary|summarize|summarise|explain|overview|quiz)\b", text):
        return "file_status"
    if re.search(r"\b(?:quiz|flashcards?|study plan|make notes)\b", text):
        return "study_action"
    if re.search(r"\b(?:summari[sz]e|summary|overview|what is (?:this|the) (?:file|document|pdf) about)\b", text):
        return "document_overview"
    if mode == "general" and not re.search(r"\b(?:my|uploaded|notes|file|document|pdf|chapter)\b", text):
        return "general_question"
    if re.search(r"\b(?:my|uploaded|notes|file|document|pdf|chapter)\b", text):
        return "document_question"
    if mode != "general":
        return "document_question"
    return None


async def route_message(question: str, mode: str | None = None) -> str:
    route = local_route(question, mode)
    if route:
        return route
    try:
        result = await groq_chat([
            {"role": "system", "content": "Classify this study assistant message. Reply with exactly one label: "
             "document_question, general_question, document_overview, study_action. "
             "If uncertain, choose document_question. No explanation."},
            {"role": "user", "content": question[:500]},
        ])
        label = result.strip().lower()
        if label in ROUTES - {"file_status", "greeting"}:
            return label
    except Exception:
        pass
    return "general_question" if mode == "general" else "document_question"
