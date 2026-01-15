import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import Request, Response


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_log(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False))


async def logging_middleware(request: Request, call_next: Callable):
    request_id = str(uuid.uuid4())
    start = time.perf_counter()

    request.state.request_id = request_id

    response: Response | None = None
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        latency_ms = int((time.perf_counter() - start) * 1000)

        base = {
            "ts": iso_now(),
            "level": "INFO" if status < 500 else "ERROR",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": status,
            "latency_ms": latency_ms,
        }

        # for /webhook add extra fields if present
        if request.url.path == "/webhook":
            base["message_id"] = getattr(request.state, "message_id", None)
            base["dup"] = getattr(request.state, "dup", None)
            base["result"] = getattr(request.state, "result", None)

        json_log(base)
