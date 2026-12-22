"""Shared eval setup. Eval-only patches live here; no app code is changed."""
import json
import logging
import os
import subprocess
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
CORPUS_DIR = EVAL_DIR / "corpus"      # course documents (gitignored)
LOCAL_DIR = EVAL_DIR / "local"        # chunk text and cached answers (gitignored)
RESULTS_DIR = EVAL_DIR / "results"    # ids and numbers only, safe to commit
SESSION_ID = "eval-c13-baseline"      # separate Pinecone namespace


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def git_state():
    if os.environ.get("EVAL_NO_GIT") == "1":
        return {"commit": "no-git", "dirty": None}

    def run(*args):
        return subprocess.run(["git", *args], cwd=EVAL_DIR, capture_output=True, text=True).stdout.strip()

    return {"commit": run("rev-parse", "--short", "HEAD"),
            "dirty": bool(run("status", "--porcelain", "--untracked-files=no"))}


class ErrorCounter(logging.Handler):
    """The app swallows many failures (empty results, empty strings) and only logs them."""

    def __init__(self):
        super().__init__(level=logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage()[:200])


def watch_errors():
    """Call after importing app modules, so their loggers already exist."""
    logging.disable(logging.INFO)
    counter = ErrorCounter()
    for logger in list(logging.root.manager.loggerDict.values()):
        if isinstance(logger, logging.Logger):
            logger.addHandler(counter)
    return counter


def force_temperature_zero(use_cache=True):
    """Roadmap 1.1 point 3: temperature 0 for every eval call.
    Groq calls also get the reply cache and key rotation (eval/groq_pool.py)."""
    from eval import groq_pool
    from llm import groq_client, openai_client

    original = openai_client.client.chat.completions.create

    async def create(*args, _original=original, **kwargs):
        kwargs["temperature"] = 0
        return await _original(*args, **kwargs)

    openai_client.client.chat.completions.create = create
    groq_pool.install(groq_client, use_cache=use_cache)
