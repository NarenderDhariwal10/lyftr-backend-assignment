import hmac, hashlib
import pytest
from httpx import AsyncClient

from app.main import app


def sig(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_webhook_invalid_signature(monkeypatch):
    monkeypatch.setattr("app.main.settings.WEBHOOK_SECRET", "testsecret")

    body = '{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
    async with AsyncClient(app=app, base_url="http://test") as ac:
        r = await ac.post("/webhook", content=body, headers={"X-Signature": "123"})
        assert r.status_code == 401
        assert r.json()["detail"] == "invalid signature"


@pytest.mark.asyncio
async def test_webhook_insert_and_duplicate(monkeypatch, tmp_path):
    monkeypatch.setattr("app.main.settings.WEBHOOK_SECRET", "testsecret")

    # use temp db
    db_file = tmp_path / "app.db"
    monkeypatch.setattr("app.main.db_path", str(db_file))
    from app.storage import MessageStore
    from app.models import init_db
    monkeypatch.setattr("app.main.store", MessageStore(str(db_file)))
    await init_db(str(db_file))

    body = '{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
    valid = sig("testsecret", body)

    async with AsyncClient(app=app, base_url="http://test") as ac:
        r1 = await ac.post("/webhook", content=body, headers={"X-Signature": valid})
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"

        r2 = await ac.post("/webhook", content=body, headers={"X-Signature": valid})
        assert r2.status_code == 200
        assert r2.json()["status"] == "ok"
