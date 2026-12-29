"""Same-origin API for the demo inbox. All credentials stay in the server process."""

import os
import re
from collections import deque
from math import ceil
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from ticketsense.groq import AGENT, CLASSIFIER, Predict, provider
from ticketsense.service import analyse

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Window:
    """Best-effort, process-wide budget. No messages or client identifiers are retained."""

    def __init__(self):
        self.times = deque()
        self.lock = Lock()

    def clear(self):
        with self.lock:
            self.times.clear()

    def wait(self):
        with self.lock:
            now = monotonic()
            while self.times and now - self.times[0] >= 3600:
                self.times.popleft()
            for seconds, limit in ((3600, 24), (60, 6)):
                if len(self.times) >= limit and self.times[-limit] + seconds > now:
                    return ceil(self.times[-limit] + seconds - now)
            self.times.append(now)
            return 0


limiter = Window()


def get_provider() -> Predict | None:
    key = os.getenv("GROQ_API_KEY")
    return provider(key) if key else None


def same_origin(request):
    host = request.headers.get("host", "").lower()
    local = re.fullmatch(r"(?:localhost|127\.0\.0\.1):\d{2,5}", host)
    hosts = {
        os.getenv(k) for k in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL", "TICKETSENSE_HOST")
    }
    if not local and (not host or host not in hosts):
        return False
    return (
        request.headers.get("origin") == ("http://" if local else "https://") + host
        and request.headers.get("x-ticketsense-client") == "inbox"
        and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"
    )


def reject(request, code, reason, **headers):
    return JSONResponse(
        {"error": reason, "request_id": request.state.rid}, status_code=code, headers=headers
    )


@app.middleware("http")
async def protect(request: Request, call_next):
    request.state.rid = uuid4().hex
    length = request.headers.get("content-length", "")
    if request.method == "POST" and not same_origin(request):
        response = reject(request, 403, "forbidden")
    elif request.method == "POST" and (
        not re.fullmatch(r"[0-9]{1,6}", length) or int(length) > 26000
    ):
        response = reject(request, 413, "invalid_ticket")
    elif (
        request.method == "POST"
        and request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        response = reject(request, 415, "invalid_ticket")
    else:
        response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.rid
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return reject(request, 422, "invalid_ticket")


@app.get("/api/desk")
def status():
    return dict(
        status="ok", live=bool(os.getenv("GROQ_API_KEY")), classifier=CLASSIFIER, agent=AGENT
    )


@app.post("/api/desk")
def desk(
    ticket: Ticket, request: Request, predict: Annotated[Predict | None, Depends(get_provider)]
):
    if predict is None:
        return reject(request, 503, "unavailable")
    if delay := limiter.wait():
        return reject(request, 429, "rate_limited", **{"Retry-After": str(delay)})
    return {"request_id": request.state.rid, **analyse(ticket.text, predict)}
