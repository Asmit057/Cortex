"""Tests for the shared-password protection."""

import time

import httpx
import pytest
import pytest_asyncio

from app.core import auth
from app.core.config import get_settings
from app.core.dependencies import get_ingestion_service, get_query_service
from app.infrastructure.database import get_session
from app.main import create_app

PROTECTED = [
    ("GET", "/api/v1/documents"),
    ("POST", "/api/v1/documents/upload"),
    ("GET", "/api/v1/documents/5cb64740-fadf-42d7-8ddd-4d2fcc0b991c"),
    ("GET", "/api/v1/documents/5cb64740-fadf-42d7-8ddd-4d2fcc0b991c/ingestion"),
    ("POST", "/api/v1/query"),
    ("POST", "/api/v1/query/stream"),
    ("GET", "/api/v1/query/5cb64740-fadf-42d7-8ddd-4d2fcc0b991c/replay"),
    ("GET", "/api/v1/config"),
]
OPEN = {"/api/v1/health", "/api/v1/auth/session", "/api/v1/auth/login", "/api/v1/auth/logout"}


def _unreachable():
    raise AssertionError("a protected handler ran without a login")


@pytest.fixture
def password(monkeypatch) -> str:
    monkeypatch.setattr(get_settings(), "APP_PASSWORD", "test-password-é")
    return "test-password-é"


@pytest_asyncio.fixture
async def client(monkeypatch):
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", False)
    app = create_app()
    for dependency in (get_ingestion_service, get_query_service, get_session):
        app.dependency_overrides[dependency] = _unreachable
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _request_args(method: str, path: str) -> dict:
    if path.endswith("/upload"):
        return {"files": {"file": ("a.pdf", b"%PDF-", "application/pdf")}}
    return {"json": {"query": "hello"}} if method == "POST" else {}


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", PROTECTED)
async def test_protected_routes_need_a_login(client, password, method, path):
    response = await client.request(method, path, **_request_args(method, path))
    assert response.status_code == 401


def test_every_api_route_is_listed_here():
    """A new route must be added to PROTECTED or, deliberately, to OPEN."""
    paths = set(create_app().openapi()["paths"])
    covered = {p.replace("5cb64740-fadf-42d7-8ddd-4d2fcc0b991c", "{id}") for _, p in PROTECTED}
    normalised = {
        "/".join("{id}" if part.startswith("{") else part for part in p.split("/"))
        for p in paths
    }
    assert normalised == covered | OPEN


@pytest.mark.asyncio
async def test_login_and_logout(client, password):
    wrong = await client.post("/api/v1/auth/login", json={"password": "nope"})
    assert wrong.status_code == 401
    assert "set-cookie" not in wrong.headers

    right = await client.post("/api/v1/auth/login", json={"password": password})
    assert right.status_code == 200
    assert "httponly" in right.headers["set-cookie"].lower()
    assert (await client.get("/api/v1/config")).status_code == 200

    await client.post("/api/v1/auth/logout")
    assert (await client.get("/api/v1/config")).status_code == 401


@pytest.mark.asyncio
async def test_changing_the_password_ends_sessions(client, password, monkeypatch):
    await client.post("/api/v1/auth/login", json={"password": password})
    monkeypatch.setattr(get_settings(), "APP_PASSWORD", "another-password")
    assert (await client.get("/api/v1/config")).status_code == 401


@pytest.mark.asyncio
async def test_forged_and_expired_cookies_are_rejected(client, password, monkeypatch):
    for value in ["", ".", "x", "9999999999.", "9999999999.abc", "abc.def"]:
        headers = {"Cookie": f"{auth.SESSION_COOKIE}={value}"}
        assert (await client.get("/api/v1/config", headers=headers)).status_code == 401

    old = time.time() - auth.SESSION_SECONDS - 10
    monkeypatch.setattr(auth.time, "time", lambda: old)
    token = auth.create_session_token()
    monkeypatch.undo()
    monkeypatch.setattr(get_settings(), "APP_PASSWORD", password)
    headers = {"Cookie": f"{auth.SESSION_COOKIE}={token}"}
    assert (await client.get("/api/v1/config", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_locked_when_a_password_is_required_but_missing(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "APP_PASSWORD", "")
    monkeypatch.setattr(get_settings(), "REQUIRE_PASSWORD", True)
    expires = "9999999999"
    forged = {"Cookie": f"{auth.SESSION_COOKIE}={expires}.{auth._sign(expires)}"}
    assert (await client.get("/api/v1/config", headers=forged)).status_code == 401
    login = await client.post("/api/v1/auth/login", json={"password": "x"})
    assert login.status_code == 503


@pytest.mark.asyncio
async def test_open_without_a_password(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "APP_PASSWORD", None)
    assert (await client.get("/api/v1/config")).status_code == 200
    session = (await client.get("/api/v1/auth/session")).json()["data"]
    assert session == {"authenticated": True, "password_required": False}
