import asyncio
from types import SimpleNamespace
import pytest
from llm import openai_client as llm

def setup(monkeypatch, replies):
    calls=[]; charged=[]
    async def create(**kwargs):
        calls.append(kwargs)
        text,reason=replies[len(calls)-1]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text),finish_reason=reason)],usage=SimpleNamespace(total_tokens=12))
    async def record(tokens): charged.append(tokens)
    monkeypatch.setattr(llm.client.chat.completions,"create",create)
    monkeypatch.setattr(llm,"record_tokens",record)
    return calls,charged

def test_summary_regenerates_instead_of_returning_cut_off_tail(monkeypatch):
    calls,charged=setup(monkeypatch,[("The last section describes", "length"),("All sections are covered. [1]", "stop")])
    result=asyncio.run(llm.get_chat_response([{"role":"user","content":"Summarize"}],"summarise"))
    assert result=="All sections are covered. [1]"
    assert len(calls)==2 and charged==[12,12]
    assert "450 words" in calls[1]["messages"][0]["content"]

def test_two_truncated_drafts_are_rejected(monkeypatch):
    calls,_=setup(monkeypatch,[("Incomplete", "length"),("Still incomplete", "length")])
    with pytest.raises(ValueError,match="incomplete answer discarded"):
        asyncio.run(llm.get_chat_response([{"role":"user","content":"Summarize"}],"summarise"))
    assert len(calls)==2

def test_complete_answer_does_not_regenerate(monkeypatch):
    calls,charged=setup(monkeypatch,[("Complete answer. [1]","stop")])
    assert asyncio.run(llm.get_chat_response([{"role":"user","content":"Explain"}]))=="Complete answer. [1]"
    assert len(calls)==1 and charged==[12]
