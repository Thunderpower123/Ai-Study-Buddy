import re
import asyncio
from typing import List

from fastapi import HTTPException

from cache.redis_client import get_chat_history, append_chat_turn
from rag.retrieve import retrieve_chunks
from chatbot.prompt_builder import build_prompt, get_node_mode, is_greeting
from chatbot.message_router import route_message
from llm.openai_client import get_chat_response
from cache.usage_limits import META_COMMANDS, budget_left, current_owner, refund_meta, take_meta

from schemas.query import QueryRequest, QueryResponse, Source
from utils.logging import get_logger

logger = get_logger(__name__)

# An answer that is nothing but the grounded refusal has no sources to show.
_REFUSAL = re.compile(r"(?:from your notes:\s*)?i could not find (?:that|this) in your notes\.?", re.I)


async def run_chat(body: QueryRequest) -> QueryResponse:

    charged_meta = False
    try:
        current_owner.set(body.owner or "")
        session_id = body.get_session_id()
        user_profile = body.get_user_profile()
        question = body.question
        mode_hint = body.get_mode_hint()  # "grounded" | "general" | None — from frontend toggle

        logger.info(f"Chat request | session={session_id} | question={question[:80]}")

        # Step 1: Load Redis chat history
        chat_history: List[dict] = await get_chat_history(session_id)
        # F7: after the cache expired (1 h TTL) Redis is empty; Node sends the last messages from
        # MongoDB so the follow-up rewriter and the prompt keep their context. The same messages
        # are stored back in Redis together with this turn (see Step 6).
        rehydrated: List[dict] = []
        if not chat_history:
            rehydrated = body.get_history()
            chat_history = rehydrated
        logger.info(f"Chat history loaded: {len(chat_history)} messages (rehydrated from Node: {bool(rehydrated)})")

        route = await route_message(question, mode_hint)
        logger.info(f"Message route: {route}")
        if route == "file_status":
            answer = "File status is available from the session document list."
            await append_chat_turn(session_id, question, answer, seed=rehydrated)
            return QueryResponse(success=True, answer=answer, mode="grounded", sources=[], confidence=None)

        if route == "greeting":
            answer = "Hi! I can help with your study materials. Upload a file or ask me a question."
            await append_chat_turn(session_id, question, answer, seed=rehydrated)
            return QueryResponse(
                success=True,
                answer=answer,
                mode="extended" if mode_hint == "general" else "grounded",
                sources=[],
                confidence=None,
            )

        # C6: everything below can call a paid model
        if not await budget_left():
            raise HTTPException(status_code=429, detail="Daily capacity reached. Please try again tomorrow.")

        if route == "general_question" and mode_hint == "general":
            answer = await get_chat_response([
                {"role": "system", "content": "You are AI Study Buddy, a study assistant. Answer from general knowledge. "
                 "Do not claim that the answer comes from uploaded documents."},
                {"role": "user", "content": question},
            ], mode="extended")
            if not answer:
                raise ValueError("Empty response from LLM")
            await append_chat_turn(session_id, question, answer, seed=rehydrated)
            return QueryResponse(success=True, answer=answer, mode="extended", sources=[], confidence=None)

        # Step 2: Retrieve chunks
        # retrieve_chunks also returns meta so we don't call detect_meta_command twice
        retrieval_args = {"owner": body.owner} if body.owner else {}
        if isinstance(body.scopeDocumentKeys, list) and body.scopeDocumentKeys:
            retrieval_args["source_keys"] = body.scopeDocumentKeys
        if isinstance(body.scopeChapter, str) and body.scopeChapter:
            retrieval_args["chapter_key"] = body.scopeChapter
        retrieval_question = f"Summarize this document: {question}" if route == "document_overview" else question
        context, sources_raw, confidence, meta = await retrieve_chunks(
            retrieval_question, session_id, chat_history, **retrieval_args
        )

        # Step 3: Handle empty context with specific messages per command type
        # meta is already resolved from retrieve_chunks — no second embedding call needed
        if not context.strip():
            if meta == "notes":
                no_doc_answer = (
                    "There are no documents in this session to make notes from. "
                    "Upload your study materials (PDF, PPTX, DOCX, or TXT) first, "
                    "then ask me to make notes."
                )
            elif meta == "summarise":
                no_doc_answer = (
                    "You haven't uploaded any documents yet. "
                    "Upload your notes first, then ask me to summarise them."
                )
            elif meta == "key_concepts":
                no_doc_answer = (
                    "No documents uploaded yet. "
                    "Upload your notes first and I'll extract all key concepts."
                )
            elif meta == "quiz":
                no_doc_answer = (
                    "There's nothing to quiz you on yet. "
                    "Upload your study materials first and I'll generate a quiz."
                )
            elif meta == "study_plan":
                no_doc_answer = (
                    "I need your notes to create a study plan. "
                    "Upload your documents first."
                )
            else:
                no_doc_answer = "I could not find this in your notes."

            return QueryResponse(
                success=True,
                answer=no_doc_answer,
                mode="grounded",
                sources=[],
                confidence="low"
            )

        # C6: meta-commands cost more, so they have their own daily limit
        if meta in META_COMMANDS:
            if not await take_meta(body.owner or session_id):
                raise HTTPException(status_code=429, detail="Daily limit for notes, quizzes and summaries reached.")
            charged_meta = True

        # Step 4: Build prompt
        # build_prompt is ASYNC — must be awaited
        # Pass meta so build_prompt doesn't need to re-detect intent either
        messages, internal_mode = await build_prompt(
            question,
            context,
            chat_history,
            user_profile=user_profile,
            mode_hint=mode_hint,
            resolved_meta=meta,
        )

        logger.info(f"Prompt built | internal_mode={internal_mode} | messages={len(messages)}")

        # Step 5: Call GPT
        # Pass internal_mode so openai_client can scale max_tokens correctly
        answer = await get_chat_response(messages, mode=internal_mode)

        if not answer:
            raise ValueError("Empty response from LLM.")  # F18: never return an empty answer as success

        # Step 6: Append this turn to the Redis history list (F7)
        # We save even for meta-commands so the student can follow up
        await append_chat_turn(session_id, question, answer, seed=rehydrated)

        # Step 7: Build sources
        sources = [
            Source(
                filename=s.get("filename", ""),
                section=s.get("section", ""),
                sourceKey=s.get("sourceKey", ""),
                pageStart=s.get("pageStart"),
                pageEnd=s.get("pageEnd"),
                citation=s.get("citation"),
            )
            for s in sources_raw
        ]
        if _REFUSAL.fullmatch(answer.strip()):
            sources = []

        # Step 8: Map internal mode → Node-safe mode
        # message.models.js only accepts enum ["grounded", "extended"]
        node_mode = get_node_mode(internal_mode)
        logger.info(f"Returning | internal_mode={internal_mode} → node_mode={node_mode}")

        return QueryResponse(
            success=True,
            answer=answer,
            mode=node_mode,
            sources=sources,
            confidence=confidence
        )

    except asyncio.CancelledError:
        if charged_meta:
            await refund_meta(body.owner or session_id)
        raise
    except HTTPException:
        if charged_meta:
            await refund_meta(body.owner or session_id)
        raise
    except Exception as e:
        if charged_meta:
            await refund_meta(body.owner or session_id)
        # F18: a real error status, so Node can tell failure from an answer.
        # The detail is generic on purpose; the cause is only in the log.
        logger.error(f"Chat pipeline failed: {e}")
        raise HTTPException(status_code=502, detail="Answer generation failed")




