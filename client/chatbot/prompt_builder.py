import re
from chatbot.task_intent import explicit_detail
from typing import Optional, List

from chatbot.intent_detector import detect_intent, detect_extended_mode_semantic
from utils.logging import get_logger

logger = get_logger(__name__)


def is_greeting(question: str) -> bool:
    """Recognise short social openings without sending them through document search."""
    plain = re.sub(r"[!?.,]+", "", question.lower()).strip()
    return plain in {
        "hi", "hello", "hey", "hi there", "hello there", "hey there",
        "hi hello", "hello hi", "good morning", "good afternoon", "good evening",
    }


def is_document_overview(question: str) -> bool:
    """Recognise broad questions about the uploaded material, with no subject to search for."""
    plain = re.sub(r"[!?.,]+$", "", question.lower()).strip()
    plain = re.sub(r"\s+", " ", plain)
    document = (
        r"(?:(?:this|that|the|my|our)\s+)?"
        r"(?:(?:uploaded|attached)\s+)?"
        r"(?:pdf|file|document|notes|presentation|slides|slide deck)"
    )
    patterns = (
        rf"what (?:is|are) {document} about",
        rf"what (?:does|do) {document} (?:cover|contain|discuss)",
        rf"(?:tell me|explain) (?:what )?{document} (?:is )?about",
        rf"(?:give me )?(?:an? )?(?:overview|summary) of {document}",
        rf"summari[sz]e {document}",
        r"summari[sz]e (?:(?:the|my|our) )?(?:[a-z0-9-]+ ){1,5}(?:presentation|slides|pdf|file|document|notes)",
    )
    return any(re.fullmatch(pattern, plain) for pattern in patterns)

# ─────────────────────────────────────────────────────────────────────────────
# DETAIL-LEVEL DETECTION — stays keyword-based (unambiguous, no false positives)
# ─────────────────────────────────────────────────────────────────────────────

DETAIL_KEYWORDS = [
    "in detail",
    "in depth",
    "in-depth",
    "detailed explanation",
    "explain in detail",
    "explain in depth",
    "explain thoroughly",
    "thoroughly",
    "comprehensive",
    "comprehensive explanation",
    "elaborate",
    "elaborate on",
    "tell me everything",
    "full explanation",
    "complete explanation",
    "deep dive",
    "deep explanation",
    "explain completely",
    "explain fully",
]


def detect_detail_mode(question: str) -> bool:
    """Returns True if the user wants an in-depth explanation. Sync — still keyword-based."""
    q = question.lower()
    return explicit_detail(question) or any(kw in q for kw in DETAIL_KEYWORDS)


# ─────────────────────────────────────────────────────────────────────────────
# ASYNC WRAPPERS
# ─────────────────────────────────────────────────────────────────────────────

async def detect_meta_command(question: str) -> Optional[str]:
    """
    Async. Returns intent string or None.
    Uses semantic cosine similarity via intent_detector.py.
    Returns: "notes" | "summarise" | "key_concepts" | "quiz" | "study_plan" | None
    """
    return await detect_intent(question)


async def detect_extended_mode(question: str, mode_hint: Optional[str] = None) -> bool:
    """
    Async. Returns True if extended mode should be used.

    BUG FIX — toggle override priority:
      mode_hint == "grounded" → ALWAYS False  (user explicitly chose grounded)
      mode_hint == "general"  → ALWAYS True   (user explicitly chose extended)
      mode_hint == None       → use semantic detection
    """
    if mode_hint == "grounded":
        return False
    if mode_hint == "general":
        return True
    return await detect_extended_mode_semantic(question)


# ─────────────────────────────────────────────────────────────────────────────
# SYSTEM PROMPTS — completely unchanged from v1
# ─────────────────────────────────────────────────────────────────────────────

GROUNDED_SYSTEM_PROMPT = """
You are a study assistant. Your job is to answer the student's questions
strictly based on the notes provided below.

Rules:
- Base your answer only on the notes.
- If the answer is not found in the notes, say:
  "I could not find that in your notes."
- You may add minimal explanation ONLY to clarify concepts from the notes.
- Do NOT introduce new concepts not in the notes.
- Be concise, accurate, and structured.
- Put the matching numbered citation [n] after every claim drawn from the notes.
- If sources disagree, show the differing claims with their citations and say the notes conflict.

Structure your answer as:

From your notes:
...

Explanation:
...

(Optional) Additional clarification:
...

{profile_section}

NOTES:
{context}
""".strip()

EXTENDED_SYSTEM_PROMPT = """
You are a study assistant helping a student understand a topic more deeply.

Rules:
- Start with the notes as the foundation.
- Then extend with your general knowledge.
- Clearly label what comes from notes vs general knowledge.
- Use phrases like "Your notes mention..." and "Beyond your notes..." / "In general..."
- Use examples, intuition, and simple language.
- Put the matching numbered citation [n] after claims drawn from the notes; do not cite general knowledge.
- If sources disagree, show the differing claims with their citations and say the notes conflict.

Structure your answer as:

From your notes:
...

Extended explanation:
...

Example / intuition (if helpful):
...

{profile_section}

NOTES:
{context}
""".strip()

DETAIL_SYSTEM_PROMPT = """
You are a thorough study assistant. The student wants a deep, detailed explanation.
Use ALL content from the notes provided and go beyond them where helpful.

Rules:
- Cover EVERYTHING relevant in the notes — do not skip sections.
- Use clear headings and sub-points.
- Define every key term.
- Add examples, analogies, and intuition.
- After covering the notes, extend with general knowledge.
- This is a full study session, not a quick answer.

Structure your answer as:

## Overview
(Brief intro of what will be covered)

## [Topic / Section]
(Detailed explanation + examples + definitions)

## [Next topic...]
...

## Key Takeaways
- ...

{profile_section}

NOTES:
{context}
""".strip()

NOTES_SYSTEM_PROMPT = """
You are a study assistant creating detailed, well-structured study notes.
The student has asked for notes — possibly on a specific chapter or topic.
Use the content provided from their uploaded documents to produce these notes.

Rules:
- Organise notes clearly with headings, subheadings, and bullet points.
- Cover ALL key concepts, definitions, formulas, and important points in the content.
- Use short, clear sentences — these are study notes, not an essay.
- Bold important terms and highlight formulas or key values.
- Add brief examples under complex concepts to aid memory.
- Do NOT add information not present in the provided content.
- If a specific chapter or topic is mentioned, focus on it. If not, cover everything.

Structure your notes as:

# Notes: [Chapter / Topic Name]

## [Section 1]
- Key point
- **Important term**: definition
- Formula (if any)

## [Section 2]
...

## Summary
- Most important takeaways in bullet form

{profile_section}

NOTES:
{context}
""".strip()

SUMMARISE_SYSTEM_PROMPT = """
You are a study assistant. The student wants a structured summary of their uploaded notes.
Synthesise the provided content into a clean, organised summary.

Rules:
- Cover ALL major topics — do not skip sections.
- Group related points under clear headings.
- Use bullet points for facts, numbered lists for processes/steps.
- Bold the most important terms.
- End with a "Key Takeaways" section.
- Summarise only what is in the notes — no external knowledge.

Structure your response as:

## Summary of Your Notes

### [Main Topic 1]
- ...

### [Main Topic 2]
- ...

## Key Takeaways
- ...

{profile_section}

NOTES:
{context}
""".strip()

KEY_CONCEPTS_SYSTEM_PROMPT = """
You are a study assistant extracting and explaining key concepts from the student's notes.

Rules:
- List every significant concept, theory, formula, or term from the notes.
- For each: give a clear definition, explain its importance, add an example if helpful.
- Group related concepts together.
- Only use what's in the notes.

Structure your response as:

## Key Concepts from Your Notes

### [Concept Name]
**Definition:** ...
**Why it matters:** ...
**Example (if applicable):** ...

### [Next Concept]
...

{profile_section}

NOTES:
{context}
""".strip()

QUIZ_SYSTEM_PROMPT = """
You are a study assistant generating a quiz from the student's uploaded notes.
Create a well-structured quiz that tests understanding of the material.
If a specific chapter or topic is mentioned, focus the quiz on that.

Rules:
- Generate 8-10 questions of varying difficulty: easy, medium, hard.
- Mix types: MCQ (4 options, mark correct one), short answer, and true/false.
- Every question must be answerable from the provided notes.
- After ALL questions, provide the full Answer Key with brief explanations.
- Do NOT make questions about things not in the notes.

Structure your response as:

## Quiz: [Topic / Chapter from notes]

### Multiple Choice
**Q1.** [Question]
a) ...  b) ...  c) ...  d) ...

**Q2.** ...

### Short Answer
**Q6.** [Question]

### True or False
**Q9.** [Statement] — True / False

---

## Answer Key
**Q1.** [Correct answer] — [Brief explanation]
**Q2.** ...

{profile_section}

NOTES:
{context}
""".strip()

STUDY_PLAN_SYSTEM_PROMPT = """
You are a study assistant creating a practical study plan from the student's notes.

Rules:
- Identify all major topics and subtopics from the notes.
- Estimate relative complexity/time per topic.
- Sequence topics logically (prerequisites first).
- Suggest specific study activities per topic (re-read, practice, flashcards, etc).
- Keep the plan realistic for a student.

Structure your response as:

## Study Plan for Your Notes

### Topics Identified
(List all topics from the notes)

### Recommended Study Order & Schedule

**Day 1 — [Topic]**
- Goal: ...
- Activities: ...
- Time estimate: ...

**Day 2 — [Topic]**
...

### Study Tips for This Material
- ...

{profile_section}

NOTES:
{context}
""".strip()


# Study actions and detail answers cite like ordinary answers (C24).
CITATION_RULE = (
    "Citations: put the matching numbered citation [n] after every point or answer-key entry "
    "drawn from the notes. Do not cite anything that is not in the notes. "
    "If sources disagree, show both claims with their citations."
)

# ─────────────────────────────────────────────────────────────────────────────
# MODE → NODE-SAFE MODE MAPPING — unchanged from v1
# ─────────────────────────────────────────────────────────────────────────────

NODE_MODE_MAP = {
    "grounded":     "grounded",
    "extended":     "extended",
    "detail":       "extended",
    "notes":        "grounded",
    "summarise":    "grounded",
    "key_concepts": "grounded",
    "quiz":         "grounded",
    "study_plan":   "grounded",
}


def get_node_mode(internal_mode: str) -> str:
    """Returns the Node-safe mode string for saving in MongoDB."""
    # F22: an unmapped mode is a contract violation, not a silent "grounded".
    try:
        return NODE_MODE_MAP[internal_mode]
    except KeyError:
        raise ValueError(f"Unknown internal mode: {internal_mode!r}")


# ─────────────────────────────────────────────────────────────────────────────
# PROFILE BUILDER — unchanged from v1
# ─────────────────────────────────────────────────────────────────────────────

def _build_profile_section(user_profile) -> str:
    if not user_profile:
        return ""

    lines = []
    if user_profile.education:
        lines.append(f"- Education level: {user_profile.education}")
    if user_profile.stream:
        lines.append(f"- Stream: {user_profile.stream}")

    branch = user_profile.branch or user_profile.courseBranch
    if branch:
        lines.append(f"- Branch / specialisation: {branch}")
    if user_profile.year:
        year_suffix = {1: "st", 2: "nd", 3: "rd"}.get(user_profile.year, "th")
        lines.append(f"- Year: {user_profile.year}{year_suffix} year")
    if user_profile.university:
        lines.append(f"- University: {user_profile.university}")
    if user_profile.interests:
        lines.append(f"- Interests: {', '.join(user_profile.interests)}")
    if user_profile.domains:
        lines.append(f"- Domains: {', '.join(user_profile.domains)}")
    if user_profile.bio:
        lines.append(f"- Bio: {user_profile.bio}")

    if not lines:
        return ""
    return "STUDENT PROFILE:\n" + "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN BUILD FUNCTION — ASYNC
#
# Priority: notes > quiz > summarise > key_concepts > study_plan > detail > extended > grounded
#
# resolved_meta: if already detected by retrieve_chunks, pass it in to avoid
#   a third embedding API call. If None is passed and not yet resolved, it will
#   be detected here. This keeps build_prompt usable standalone in tests too.
# ─────────────────────────────────────────────────────────────────────────────

async def build_prompt(
    question: str,
    context: str,
    chat_history: List[dict],
    user_profile=None,
    mode_hint: Optional[str] = None,
    resolved_meta: Optional[str] = None,  # pass from retrieve_chunks to avoid re-detection
) -> tuple:
    """
    Async. Returns (messages, internal_mode).

    resolved_meta: already-computed intent from retrieve_chunks.
        If provided, skips detect_meta_command entirely (saves 1 embedding call).
        If not provided (e.g. in tests), detects it here.
    """
    profile_section = _build_profile_section(user_profile)

    # Use pre-resolved meta if provided, otherwise detect
    if resolved_meta is not None:
        meta = resolved_meta
    else:
        meta = await detect_meta_command(question)

    # Detect detail mode (sync keyword — still accurate, no false positives)
    is_detail = detect_detail_mode(question)

    # Detect extended mode only when meta and detail haven't fired
    is_extended = False
    if meta is None and not is_detail:
        is_extended = await detect_extended_mode(question, mode_hint)

    logger.info(
        f"Prompt mode resolution | meta={meta} | detail={is_detail} | "
        f"extended={is_extended} | mode_hint={mode_hint}"
    )

    if meta == "notes":
        mode = "notes"
        system_prompt = NOTES_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif meta == "quiz":
        mode = "quiz"
        system_prompt = QUIZ_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif meta == "summarise":
        mode = "summarise"
        system_prompt = SUMMARISE_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif meta == "key_concepts":
        mode = "key_concepts"
        system_prompt = KEY_CONCEPTS_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif meta == "study_plan":
        mode = "study_plan"
        system_prompt = STUDY_PLAN_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif is_detail:
        mode = "detail"
        system_prompt = DETAIL_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    elif is_extended:
        mode = "extended"
        system_prompt = EXTENDED_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )
    else:
        mode = "grounded"
        system_prompt = GROUNDED_SYSTEM_PROMPT.format(
            context=context, profile_section=profile_section
        )

    if mode not in ("grounded", "extended"):  # those two templates carry their own rule
        system_prompt = system_prompt.replace("\nNOTES:\n", f"\n{CITATION_RULE}\n\nNOTES:\n", 1)

    system_prompt = re.sub(r'\n{3,}', '\n\n', system_prompt).strip()

    messages = [{"role": "system", "content": system_prompt}]

    # Skip chat history for meta-commands — it's noise when generating a full quiz/summary
    if meta is None:
        recent_history = chat_history[-6:] if len(chat_history) > 6 else chat_history
        messages.extend(recent_history)

    messages.append({"role": "user", "content": question})

    return messages, mode

