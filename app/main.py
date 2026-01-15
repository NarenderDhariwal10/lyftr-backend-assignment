import hmac
import hashlib
import re
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.models import init_db, now_iso
from app.storage import MessageStore, sqlite_path_from_url
from app.logging_utils import logging_middleware
from app.metrics import metrics, LatencyTimer


E164_RE = re.compile(r"^\+\d+$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class WebhookMessage(BaseModel):
    message_id: str = Field(..., min_length=1)
    from_: str = Field(..., alias="from")
    to: str
    ts: str
    text: Optional[str] = Field(default=None, max_length=4096)

    @field_validator("from_")
    @classmethod
    def validate_from(cls, v: str):
        if not E164_RE.match(v):
            raise ValueError("from must be in E.164-like format")
        return v

    @field_validator("to")
    @classmethod
    def validate_to(cls, v: str):
        if not E164_RE.match(v):
            raise ValueError("to must be in E.164-like format")
        return v

    @field_validator("ts")
    @classmethod
    def validate_ts(cls, v: str):
        if not TS_RE.match(v):
            raise ValueError("ts must be ISO-8601 UTC with Z suffix")
        # also ensure parseable
        datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ")
        return v


def compute_sig(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


settings = get_settings()
db_path = sqlite_path_from_url(settings.DATABASE_URL)
store = MessageStore(db_path)

app = FastAPI(title="Lyftr Webhook API", version="1.0.0")
app.middleware("http")(logging_middleware)


@app.on_event("startup")
async def startup_event():
    # schema apply even if secret missing (readiness will fail)
    await init_db(db_path)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    t = LatencyTimer()
    response = await call_next(request)
    ms = t.stop_ms()
    metrics.observe_latency_ms(ms)
    metrics.inc_http(request.url.path, str(response.status_code))
    return response


@app.get("/health/live")
async def health_live():
    return {"status": "live"}


@app.get("/health/ready")
async def health_ready():
    if not settings.WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="WEBHOOK_SECRET missing")
    ok = await store.ping()
    if not ok:
        raise HTTPException(status_code=503, detail="db unreachable")
    return {"status": "ready"}


@app.post("/webhook")
async def webhook(
    request: Request,
    x_signature: Optional[str] = Header(default=None, alias="X-Signature"),
):
    raw = await request.body()

    if not settings.WEBHOOK_SECRET:
        # spec: startup should fail OR /ready never 200.
        # We'll enforce /ready fails; /webhook returns 503.
        request.state.result = "secret_missing"
        metrics.inc_webhook("secret_missing")
        raise HTTPException(status_code=503, detail="WEBHOOK_SECRET missing")

    if not x_signature:
        request.state.result = "invalid_signature"
        metrics.inc_webhook("invalid_signature")
        raise HTTPException(status_code=401, detail="invalid signature")

    expected = compute_sig(settings.WEBHOOK_SECRET, raw)
    if not hmac.compare_digest(expected, x_signature):
        request.state.result = "invalid_signature"
        metrics.inc_webhook("invalid_signature")
        raise HTTPException(status_code=401, detail="invalid signature")

    # valid signature → validate payload
    try:
        payload = WebhookMessage.model_validate_json(raw)
    except Exception:
        request.state.result = "validation_error"
        metrics.inc_webhook("validation_error")
        raise

    request.state.message_id = payload.message_id

    row = {
        "message_id": payload.message_id,
        "from_msisdn": payload.from_,
        "to_msisdn": payload.to,
        "ts": payload.ts,
        "text": payload.text,
        "created_at": now_iso(),
    }

    created, err = await store.insert_message(row)
    if err:
        request.state.result = "db_error"
        request.state.dup = False
        metrics.inc_webhook("db_error")
        return {"status": "ok"}  # still safe response, no traces

    if created:
        request.state.result = "created"
        request.state.dup = False
        metrics.inc_webhook("created")
    else:
        request.state.result = "duplicate"
        request.state.dup = True
        metrics.inc_webhook("duplicate")

    return {"status": "ok"}


@app.get("/messages")
async def get_messages(
    limit: int = 50,
    offset: int = 0,
    from_: Optional[str] = None,
    since: Optional[str] = None,
    q: Optional[str] = None,
):
    # manual bounds as per spec
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="limit must be 1..100")
    if offset < 0:
        raise HTTPException(status_code=422, detail="offset must be >= 0")

    if from_ is not None and not E164_RE.match(from_):
        raise HTTPException(status_code=422, detail="from must be E.164-like")

    if since is not None:
        if not TS_RE.match(since):
            raise HTTPException(status_code=422, detail="since must be ISO-8601 UTC with Z")
        datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ")

    data, total = await store.list_messages(limit, offset, from_, since, q)
    return {
        "data": data,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/stats")
async def stats():
    return await store.stats()


@app.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics():
    return metrics.render()
