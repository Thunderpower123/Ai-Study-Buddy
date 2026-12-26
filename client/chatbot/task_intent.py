"""Explicit task instructions; distinguish doing a task from asking about its name."""
import re

def normalized(question):
    return re.sub(r"\s+", " ", question.lower().replace("’", "'")).strip()

def information_question(question):
    q = normalized(question)
    if document_overview(q): return False
    return bool(re.match(r"^(?:what (?:is|are|does|do)|define|what's the (?:meaning|definition))\b", q))

def document_overview(question):
    q = normalized(question).rstrip("?!.,")
    return bool(re.match(r"^what (?:is|are) (?:this|that|the|my|our) (?:pdf|file|document|presentation|slides|notes) about(?:\b|,)", q))

def explicit_task(question):
    q=normalized(question)
    if information_question(q) and not re.match(r"^what are the (?:key concepts|most important topics)\b", q): return None
    action=bool(re.search(r"\b(?:make|create|generate|prepare|write|note|give|need|want|turn|list|extract|pull|highlight|plan|organis[ez]e|organize|banao|banado|likho|do)\b",q))
    if (re.search(r"\b(?:quiz me|test my (?:knowledge|understanding)|ask me (?:some )?questions|practice questions|check how much i (?:know|remember)|sawal pucho)\b",q)
        or action and re.search(r"\b(?:quiz|mcqs?|flashcards?)\b",q)): return "quiz"
    if ((action and re.search(r"\b(?:study plan|revision plan|revision schedule|study schedule|day-wise schedule|roadmap|plan my revision)\b",q))
        or re.search(r"\b(?:how should i (?:study|prepare|revise)|in what order should i study|how (?:do|should) i (?:split|allocate) (?:them|my time|the time))\b",q)
        or re.match(r"^(?:a )?roadmap to (?:finish|study|learn|cover)\b",q)): return "study_plan"
    if (re.search(r"\b(?:summari[sz]e|sum up|tl;?dr)\b",q)
        or (action and re.search(r"\b(?:summary|gist|overview)\b",q))
        or re.match(r"^(?:short|brief|quick) (?:overview|summary)\b",q)
        or document_overview(q)): return "summarise"
    if ((action and re.search(r"\b(?:notes|note down)\b",q))
        or re.match(r"^notes? (?:banao|banado|bana do|likho)\b",q)): return "notes"
    if ((action and re.search(r"\b(?:key concepts|important terms|main points|core definitions|fundamentals|important topics)\b",q))
        or re.search(r"\b(?:which ideas must i remember|what are the (?:key concepts|most important topics))\b",q)
        or re.match(r"^main points (?:of|from)\b",q)): return "key_concepts"
    return None

def explicit_extension(question):
    q=normalized(question)
    return bool(re.search(
        r"\b(?:go beyond (?:my |the )?notes|(?:your )?own knowledge|general knowledge|add what you know|"
        r"outside (?:this |the |my )?(?:pdf|file|document|notes)|aren't in (?:the |my )?(?:document|notes)|"
        r"do(?:n't| not) limit yourself to (?:the |my )?(?:upload|notes))\b",q))

def explicit_detail(question):
    q=normalized(question)
    if information_question(q): return False
    return bool(re.search(r"\b(?:more detail|in detail|elaborate|step[ -]by[ -]step|go deeper|thorough explanation|expand (?:it|that|this)|too short)\b",q))
