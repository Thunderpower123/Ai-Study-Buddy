"""Verify complete large-document summary generation using the saved indexed corpus text."""
import asyncio,json,sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chatbot.prompt_builder import build_prompt
from llm.openai_client import get_chat_response
root=Path(__file__).resolve().parents[1]
chunks=json.loads((root/"eval/local/chunks.json").read_text(encoding="utf8"))["mach"]
context="\n\n---\n\n".join(f"[{i}] {text}" for i,text in enumerate(chunks,1))
async def run():
    messages,_=await build_prompt("Summarize the whole document covering every major section with citations.",context,[],resolved_meta="summarise")
    answer=await get_chat_response(messages,mode="summarise")
    assert re.search(r"stepper",answer,re.I), "The final major section was omitted"
    assert re.search(r"\[\d+\]",answer)
    assert answer.rstrip().endswith((".","!","?", "]", "*")), "Summary ends with an unfinished fragment"
    Path(sys.argv[1]).write_text(json.dumps({"answer":answer,"coverage_final_section":True,"complete":True},ensure_ascii=False,indent=2),encoding="utf8")
    print("DAY11_LARGE_SUMMARY_COMPLETE=true")
asyncio.run(run())
