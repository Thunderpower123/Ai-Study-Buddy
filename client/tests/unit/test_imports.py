"""F11: one import style, and the service imports from a clean environment."""
import ast
import importlib
import pathlib
from unittest.mock import MagicMock

CLIENT = pathlib.Path(__file__).resolve().parents[2]
SKIP = {"venv", ".venv", "site-packages", "__pycache__", "tests"}


def test_no_client_prefixed_imports():
    bad = []
    for path in CLIENT.rglob("*.py"):
        if SKIP & set(path.relative_to(CLIENT).parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            bad += [f"{path.name}:{node.lineno}" for n in names if n.split(".")[0] == "client"]
    assert bad == []


def test_service_imports(monkeypatch):
    import pinecone

    monkeypatch.setattr(pinecone, "Pinecone", MagicMock())  # constructor would hit the network
    assert importlib.import_module("main").app.title
