import hmac, hashlib
import pytest
from httpx import AsyncClient
from app.main import app


def sig(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_stats(monkeypatch, tmp_path):
    monkeypatch.setattr("app.main.settings.WEBHOOK_SECRET", "testsecret")

    db_file = tmp_path / "app.db"
    monkeypatch.setattr("app.main.db_path", str(db_file))
    from app.storage import MessageStore
    from app.models import init_db
    monkeypatch.setattr("app.main.store", MessageStore(str(db_file)))
    await init_db(str(db_file))

    msgs = [
        '{"message_id":"m1","from":"+911111111111","to":"+14155550100","ts":"2025-01-15T09:00:00Z","text":"A"}',
        '{"message_id":"m2","from":"+911111111111","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"B"}',
        '{"message_id":"m3","from":"+922222222222","to":"+14155550100","ts":"2025-01-15T11:00:00Z","text":"C"}',
    ]

    async with AsyncClient(app=app, base_url="http://test") as ac:
        for b in msgs:
            await ac.post("/webhook", content=b, headers={"X-Signature": sig("testsecret", b)})

        r = await ac.get("/stats")
        js = r.json()

        assert js["total_messages"] == 3
        assert js["senders_count"] == 2
        assert js["first_message_ts"] == "2025-01-15T09:00:00Z"
        assert js["last_message_ts"] == "2025-01-15T11:00:00Z"
        assert js["messages_per_sender"][0]["count"] == 2
