import asyncio
import pytest
from chatbot.task_intent import explicit_task, explicit_detail, explicit_extension

@pytest.mark.parametrize("question,expected", [
    ("Please generate flashcards for these chemistry pages", "quiz"),
    ("Write revision notes about fluid mechanics", "notes"),
    ("Give me a brief overview of the attached handout", "summarise"),
    ("List the core definitions in chapter eight", "key_concepts"),
    ("How should I revise this material before Monday?", "study_plan"),
    ("Please create a revision schedule for next month", "study_plan"),
    ("Notes bana do organic chemistry ke", "notes"),
    ("What is a revision schedule according to the author?", None),
    ("What does the quiz timetable say about Tuesday?", None),
    ("Define the key concept behind recursion", None),
    ("What is the summary table used for?", None),
    ("What does general knowledge mean?", None),
])
def test_instructions_vs_mentions(question, expected):
    assert explicit_task(question) == expected

def test_extension_and_detail_preserve_explicit_source_policy():
    assert explicit_extension("Use your own knowledge to add practical examples")
    assert explicit_detail("Walk me through the proof step-by-step")

def test_simple_fact_vs_followup_context_floor():
    from rag.retrieve import minimum_passages
    assert minimum_passages("Define voltage", []) == 1
    assert minimum_passages("Compare voltage and current", []) == 2
    assert minimum_passages("What about the other type?", [{"role":"user","content":"Earlier question"}]) == 2

def test_eval_embedding_trace_uses_request_order(monkeypatch):
    from eval import run_retrieval as ev
    ev.captured.clear()
    async def embed(text):
        await asyncio.sleep(.02 if text == "original" else 0)
        return [1,0] if text == "original" else [0,1]
    monkeypatch.setattr(ev, "_embed", embed)
    async def run():
        await asyncio.gather(ev.embed_and_record("original"),ev.embed_and_record("variant"))
    asyncio.run(run())
    assert ev.captured["question_vector"] == [1,0]
    ev.captured.clear()
