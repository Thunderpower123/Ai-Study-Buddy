"""C15: service authentication, production docs, and API headers."""
import importlib

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from utils.auth import verify_service_key


@pytest.mark.parametrize("key", [None, "wrong", "café"])
def test_reject_invalid_key(key):
    headers = [] if key is None else [(b"x-service-key", key.encode("utf-8"))]
    with pytest.raises(HTTPException) as exc:
        verify_service_key(Request({"type": "http", "headers": headers}))
    assert exc.value.status_code == 401


def test_accept_valid_key():
    verify_service_key(Request({"type": "http", "headers": [(b"x-service-key", b"test-service-key")]}))


@pytest.mark.parametrize("production", [False, True])
def test_docs_and_headers(monkeypatch, production):
    import main
    from config.settings import settings
    original = settings.NODE_ENV
    try:
        monkeypatch.setattr(settings, "NODE_ENV", "production" if production else "development")
        importlib.reload(main)
        # No context manager: do not run startup warmup or call external services.
        client = TestClient(main.app)
        for path in ["/docs", "/redoc", "/openapi.json"]:
            response = client.get(path)
            assert response.status_code == (404 if production else 200)
        for path in ["/health", "/missing"]:
            response = client.get(path)
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["x-frame-options"] == "DENY"
            assert ("strict-transport-security" in response.headers) == production
    finally:
        monkeypatch.setattr(settings, "NODE_ENV", original)
        importlib.reload(main)


def test_unhandled_error_has_security_headers():
    from main import SecureFastAPI
    app = SecureFastAPI()
    @app.get("/boom")
    def boom():
        raise RuntimeError("private detail")
    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert response.status_code == 500
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "private detail" not in response.text
