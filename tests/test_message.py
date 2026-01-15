import hmac, hashlib
import pytest
from httpx import AsyncClient

from app.main import app


def sig(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_messages_pagination_filters(monkeypatch, tmp_path):
    monkeypatch.setattr("app.main.settings.WEBHOOK_SECRET", "testsecret")

    db_file = tmp_path / "app.db"
    monkeypatch.setattr("app.main.db_path", str(db_file))
    from app.storage import MessageStore
    from app.models import init_db
    monkeypatch.setattr("app.main.store", MessageStore(str(db_file)))
    await init_db(str(db_file))

    msgs = [
        '{"message_id":"m1","from":"+911111111111","to":"+14155550100","ts":"2025-01-15T09:00:00Z","text":"Earlier"}',
        '{"message_id":"m2","from":"+911111111111","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}',
        '{"message_id":"m3","from":"+922222222222","to":"+14155550100","ts":"2025-01-15T11:00:00Z","text":"Another"}',
    ]

    async with AsyncClient(app=app, base_url="http://test") as ac:
        for b in msgs:
            await ac.post("/webhook", content=b, headers={"X-Signature": sig("testsecret", b)})

        r = await ac.get("/messages?limit=2&offset=0")
        assert r.status_code == 200
        js = r.json()
        assert js["limit"] == 2
        assert js["offset"] == 0
        assert js["total"] == 3
        assert len(js["data"]) == 2

        r2 = await ac.get("/messages?from=+911111111111")
        assert r2.json()["total"] == 2

        r3 = await ac.get("/messages?since=2025-01-15T10:00:00Z")
        assert r3.json()["total"] == 2

        r4 = await ac.get("/messages?q=hello")
        assert r4.json()["total"] == 1
