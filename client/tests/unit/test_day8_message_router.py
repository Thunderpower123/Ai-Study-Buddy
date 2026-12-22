import pytest
from chatbot.message_router import local_route, route_message


@pytest.mark.parametrize("question,expected", [
    ("I have uploaded a file, isn't it?", "file_status"),
    ("Has my PDF processed?", "file_status"),
    ("Give me an overview of this file", "document_overview"),
    ("Quiz me on these notes", "study_action"),
    ("What is in chapter 3?", "document_question"),
    ("hello", "greeting"),
])
def test_local_routes(question, expected):
    assert local_route(question) == expected


@pytest.mark.asyncio
async def test_groq_failure_falls_back_to_grounded(monkeypatch):
    async def unavailable(_messages):
        return ""
    monkeypatch.setattr("chatbot.message_router.groq_chat", unavailable)
    assert await route_message("Explain the core idea") == "document_question"
    assert await route_message("Explain the core idea", "general") == "general_question"
