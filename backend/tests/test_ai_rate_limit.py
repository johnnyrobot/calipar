"""Exercise AI quotas offline with disposable data and the real mock responses."""
import asyncio
import os
from unittest.mock import AsyncMock

os.environ.setdefault("DATABASE_URL", "sqlite:///./ci.db")
os.environ.setdefault("DEMO_MODE_ENABLED", "false")

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from database import get_session
from main import app
from models.ai_usage import AIEndpoint, AIUsage, RateLimitConfig
from models.user import User, UserRole
from routers.ai import (ChatRequest, compliance_chat_stream, gemini_service,
                        rate_limiter, track_usage)
from routers.auth import get_current_user

CASES = [
    ("expand", {"bullets": ["Sample"]}, AIEndpoint.EXPAND),
    ("equity-check", {"review_id": "00000000-0000-0000-0000-000000000001",
                      "section_content": {}}, AIEndpoint.EQUITY_CHECK),
    ("chat", {"message": "Sample"}, AIEndpoint.CHAT),
    ("chat/stream", {"message": "Sample"}, AIEndpoint.CHAT_STREAM),
    ("socratic", {"section_key": "sample"}, AIEndpoint.SOCRATIC),
    ("analyze", {"data": {}}, AIEndpoint.ANALYZE),
]


@pytest.fixture
def client_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'quota.db'}")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(gemini_service, "client", None)
    with Session(engine, expire_on_commit=False) as db:
        user = User(email="quota@example.org", full_name="Test User",
                    firebase_uid="quota", role=UserRole.FACULTY)
        db.add(user)
        db.add(RateLimitConfig(target_type="user", target_value=str(user.id),
                               requests_per_minute=1))
        db.commit()
        monkeypatch.setitem(app.dependency_overrides, get_session, lambda: db)
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
        yield TestClient(app), db
    engine.dispose()


@pytest.mark.parametrize("route,payload,endpoint", CASES)
def test_quota(client_db, route, payload, endpoint):
    client, db = client_db
    url = f"/api/ai/{route}"
    first = client.post(url, json=payload)
    assert first.status_code == 200
    if endpoint == AIEndpoint.CHAT_STREAM:
        assert first.text.endswith("data: [DONE]\n\n")
    second = client.post(url, json=payload)
    assert second.status_code == 429
    detail = second.json()["detail"]
    assert detail["error"] == "rate_limit_exceeded"
    assert detail["message"] == "Rate limit exceeded: 1/1 requests per minute"
    assert detail["limit_type"] == "minute"
    assert detail["current_count"] == detail["limit"] == 1
    assert second.headers["X-RateLimit-Limit"] == "1"
    assert second.headers["X-RateLimit-Remaining"] == "0"
    assert second.headers["X-RateLimit-Reset"] == detail["reset_time"]
    assert second.headers["Retry-After"].isdigit()
    usage = db.exec(select(AIUsage)).one()
    assert usage.endpoint == endpoint and usage.success and usage.model_name == "mock"


def test_auth_before_quota(client_db, monkeypatch):
    client, db = client_db
    monkeypatch.delitem(app.dependency_overrides, get_current_user)
    check = AsyncMock()
    monkeypatch.setattr(rate_limiter, "check_rate_limit", check)
    for route, payload, _ in CASES:
        response = client.post(f"/api/ai/{route}", json=payload)
        assert response.status_code == 401
        assert response.json()["detail"] == "Authorization header required"
    check.assert_not_awaited()
    assert not db.exec(select(AIUsage)).all()


def test_shared_quota(client_db):
    client, db = client_db
    assert client.post("/api/ai/expand", json={"bullets": ["Sample"]}).status_code == 200
    assert client.post("/api/ai/chat", json={"message": "Sample"}).status_code == 429
    assert db.exec(select(AIUsage)).one().endpoint == AIEndpoint.EXPAND


def test_stream_failure(client_db, monkeypatch):
    async def broken_stream(**kwargs):
        yield "partial"
        raise ValueError("synthetic failure")

    client, db = client_db
    monkeypatch.setattr(gemini_service, "chat_stream", broken_stream)
    response = client.post("/api/ai/chat/stream", json={"message": "Sample"})
    assert response.text == "data: partial\n\ndata: [ERROR] synthetic failure\n\n"
    usage = db.exec(select(AIUsage)).one()
    assert not usage.success and usage.endpoint == AIEndpoint.CHAT_STREAM


def test_interrupted_stream(client_db):
    _, db = client_db
    user = db.exec(select(User)).one()

    async def interrupt():
        response = await compliance_chat_stream(
            ChatRequest(message="Sample"), track_usage(db, user, AIEndpoint.CHAT_STREAM)
        )
        assert (await anext(response.body_iterator)).startswith("data: ")
        await response.body_iterator.aclose()

    asyncio.run(interrupt())
    usage = db.exec(select(AIUsage)).one()
    assert usage.endpoint == AIEndpoint.CHAT_STREAM and not usage.success
