"""TicketSense inbox with isolated public sessions and private owner access."""

import hmac
import json
import os
import re
import secrets
import time
import uuid
from collections import UserDict
from contextlib import contextmanager
from hashlib import sha256
from math import ceil
from pathlib import Path
from threading import Lock, local

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from openai import APIConnectionError, InternalServerError, OpenAI, RateLimitError
from pydantic import BaseModel, ConfigDict, Field, field_validator

if __package__:
    from . import _engine as engine
else:
    from api import _engine as engine


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
ORDER_FILE = Path(__file__).with_name("orders.json")
TOOL_ACTIVITY = {
    "get_order": "Looked up the order",
    "track_shipment": "Checked shipment details",
    "get_refund_status": "Checked the refund record",
    "get_policy": "Checked the store policy",
    "cancel_order": "Cancelled the demo order",
    "handoff_to_human": "Requested human review",
}


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def meaningful_text(cls, text):
        if not text.strip():
            raise ValueError("A ticket message is required")
        return text


COOKIE = "__Host-ticketsense"
SESSION_SECONDS = 7200
VISITOR = "__Host-ticketsense-visitor"
BURST, HOURLY = 6, 24
guest_usage = {}
usage_lock = Lock()


def inbox_request(request):
    """Only the first-party inbox can opt into the public ticket flow."""
    h = request.headers
    if (
        request.url.path != "/api/desk"
        or request.query_params
        or h.get("X-TicketSense-Client") != "inbox"
        or h.get("Sec-Fetch-Site", "same-origin") != "same-origin"
    ):
        return False
    host = h.get("host", "").lower()
    local = re.fullmatch(r"(?:localhost|127\.0\.0\.1):[0-9]{2,5}", host)
    if not local and host not in {
        "ticketsense-kartly.vercel.app",
        "ticketsense-kartly-karthiks-projects-99402b85.vercel.app",
    }:
        return False
    if request.method == "GET":
        return True
    origin = ("http://" if local else "https://") + host
    return (
        request.method == "POST"
        and h.get("origin") == origin
        and h.get("content-type", "").split(";")[0].lower() == "application/json"
    )


def guest_wait(request):
    """Best-effort per-worker burst protection. Keep no text or raw addresses."""
    address = (
        request.headers.get("x-vercel-forwarded-for")
        or request.headers.get("x-real-ip")
        or (request.client.host if request.client else "unknown")
    )
    client = hmac.new(
        os.getenv("TICKETSENSE_ACCESS_HASH", "").encode(),
        address.split(",")[0].strip().encode(),
        sha256,
    ).digest()
    now = time.monotonic()
    with usage_lock:
        for key in list(guest_usage):
            if guest_usage[key][-1] <= now - 3600:
                del guest_usage[key]
        window = [t for t in guest_usage.get(client, ()) if t > now - 3600]
        for seconds, limit in ((3600, HOURLY), (60, BURST)):
            if len(window) >= limit and window[-limit] > now - seconds:
                return max(1, ceil(window[-limit] + seconds - now))
        if client not in guest_usage and len(guest_usage) >= 2048:
            return 60
        guest_usage[client] = [*window, now]
        return 0


def visitor_cookie(request):
    return (
        VISITOR
        if request.headers.get("host", "").endswith(".vercel.app")
        else "ticketsense-local-visitor"
    )


def allow_visitor(request):
    return (
        request.state.inbox
        and not request.headers.get("authorization")
        and signed_token_valid(
            request.cookies.get(visitor_cookie(request)),
            "visit",
            SESSION_SECONDS,
            os.getenv("TICKETSENSE_ACCESS_HASH", ""),
        )
    )


def signed_token_valid(value, purpose, max_age, expected):
    if not expected or not isinstance(value, str):
        return False
    parts = value.split(".")
    if (
        len(parts) != 4
        or parts[0] != purpose
        or not re.fullmatch(r"[0-9]{10}", parts[1])
        or not re.fullmatch(r"[a-f0-9]{32}", parts[2])
        or not re.fullmatch(r"[a-f0-9]{64}", parts[3])
    ):
        return False
    if not -5 <= time.time() - int(parts[1]) <= max_age:
        return False
    signature = hmac.new(expected.encode(), ".".join(parts[:3]).encode(), sha256).hexdigest()
    return hmac.compare_digest(parts[3], signature)


async def sign_in(request):
    # A browser form has only a short-lived signed proof, never the workspace code or model key.
    denied = JSONResponse(
        {"error": "Sign-in expired. Reopen the private launcher."}, status_code=401
    )
    size = request.headers.get("content-length", "")
    if (
        request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded"
        or not re.fullmatch(r"[0-9]{1,3}", size)
        or int(size) > 256
    ):
        return denied
    data = await request.body()
    if not data.startswith(b"proof=") or not data.isascii():
        return denied
    proof = data[6:].decode("ascii")
    expected = os.getenv("TICKETSENSE_ACCESS_HASH", "")
    if not signed_token_valid(proof, "open", 90, expected):
        return denied
    msg = f"session.{int(time.time())}.{secrets.token_hex(16)}"
    signed = msg + "." + hmac.new(expected.encode(), msg.encode(), sha256).hexdigest()
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        COOKIE,
        signed,
        max_age=SESSION_SECONDS,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return response


def is_owner(request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    expected = os.getenv("TICKETSENSE_ACCESS_HASH", "")
    if scheme.lower() == "bearer" and token and expected:
        return hmac.compare_digest(sha256(token.encode()).hexdigest().encode(), expected.encode())
    return signed_token_valid(request.cookies.get(COOKIE), "session", SESSION_SECONDS, expected)


@app.middleware("http")
async def protect(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex
    request.state.owner = is_owner(request)
    request.state.inbox = inbox_request(request)
    desk_post = request.method == "POST" and request.url.path == "/api/desk"
    if desk_post and request.query_params.get("login") == "1":
        response = await sign_in(request)
    elif (
        desk_post
        and request.query_params.get("logout") == "1"
        and request.headers.get("X-TicketSense-Lock") == "1"
    ):
        response = JSONResponse({"live": False})
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    elif request.method == "POST" and not (request.state.owner or allow_visitor(request)):
        response = JSONResponse(
            {"error": "unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
        )
    elif desk_post and (
        not request.headers.get("content-length", "").isdigit()
        or len(request.headers["content-length"]) > 6
        or int(request.headers["content-length"]) > 26000
    ):
        response = JSONResponse({"error": "invalid_ticket"}, status_code=413)
    elif request.method == "POST" and not os.getenv("GROQ_API_KEY"):
        response = JSONResponse({"error": "unavailable"}, status_code=503)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = (
        "Authorization, Cookie, X-TicketSense-Client"
        if request.state.inbox
        else "Authorization, Cookie"
    )
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.exception_handler(RequestValidationError)
async def rejected(request: Request, err: RequestValidationError):
    # Invalid input can include private text. Do not echo Pydantic's raw error payload.
    return JSONResponse(
        {"error": "invalid_ticket", "request_id": request.state.request_id}, status_code=422
    )


@app.get("/api/desk")
def status(request: Request):
    secret = os.getenv("TICKETSENSE_ACCESS_HASH", "")
    guest = bool(request.state.inbox and not request.headers.get("authorization") and secret)
    info = dict(
        status="ok",
        live=bool(os.getenv("GROQ_API_KEY") and (guest or request.state.owner)),
        classifier=engine.CHOSEN_MODEL,
        agent=engine.AGENT_MODEL,
    )
    if request.state.inbox:
        info["owner"] = request.state.owner
    response = JSONResponse(info)
    if guest and not request.state.owner and not allow_visitor(request):
        msg = f"visit.{int(time.time())}.{secrets.token_hex(16)}"
        signed = msg + "." + hmac.new(secret.encode(), msg.encode(), sha256).hexdigest()
        name = visitor_cookie(request)
        response.set_cookie(
            name,
            signed,
            max_age=SESSION_SECONDS,
            path="/",
            secure=name == VISITOR,
            httponly=True,
            samesite="strict",
        )
    return response


class RequestOrders(local, UserDict):
    """FastAPI runs this synchronous endpoint and all its tools on one worker thread."""

    def __init__(self):
        self.data = {}


engine.DB = RequestOrders()


@contextmanager
def scenario():
    try:
        engine.DB.data = json.loads(ORDER_FILE.read_text(encoding="utf8"))
        yield
    finally:
        engine.DB.clear()


def groq_caller(client, deadline):
    """A shared time limit includes classification, agent steps and the one retry."""
    retry_left = True

    def call(messages, model, json_mode=True, max_tokens=engine.MAX_TOKENS, call_id=None):
        nonlocal retry_left
        params = engine._request(model, messages, json_mode, max_tokens)
        while True:
            remaining = deadline - time.monotonic()
            if remaining < 0.5:
                raise TimeoutError
            try:
                response = client.chat.completions.create(**params, timeout=min(8.0, remaining))
                return {"content": response.choices[0].message.content or ""}
            except (RateLimitError, APIConnectionError, InternalServerError) as err:
                if not retry_left:
                    raise
                wait = 0.35
                if isinstance(err, RateLimitError):
                    # A daily limit or long cooldown goes directly to the review queue.
                    try:
                        wait = float(err.response.headers.get("retry-after", "inf"))
                    except (TypeError, ValueError):
                        wait = float("inf")
                    if not 0 <= wait <= 2:
                        raise
                if deadline - time.monotonic() < wait + 1:
                    raise
                retry_left = False
                time.sleep(wait)

    return call


def failure_code(source):
    if source == "ai":
        return None
    if source.startswith("fallback: verify failed:"):
        return "verification_failed"
    return {
        "fallback: RateLimitError": "rate_limited",
        "fallback: TimeoutError": "timeout",
        "fallback: APITimeoutError": "timeout",
        "fallback: invalid AI answer": "invalid_response",
        "fallback: step limit": "step_limit",
        "fallback: multiple orders": "multiple_orders",
    }.get(source, "provider_unavailable")


def analyse(ticket, data, call):
    # The browser supplies only a ticket. It cannot override models, prompts or order data.
    ids = engine.order_ids(ticket.text)
    if len(ids) == 1 and ids.issubset(engine.DB):
        data["order_id"] = next(iter(ids))
    label = engine.classify(
        ticket.text, engine.WINNER, engine.CHOSEN_MODEL, call=call, call_id="p6"
    )
    data.update(
        intent=label["intent"],
        confidence=label["confidence"],
        error=failure_code(label["decided_by"]),
    )
    if not label["valid"]:
        data["activity"].append("Could not confirm the ticket intent")
        return
    data["activity"].append("Classified the customer request")
    if label["needs_human"] or label["intent"] not in engine.AGENT_INTENTS:
        return
    # Reuse the same cancellation check as the tool before spending more of
    # the shared visitor allowance on a conditional or withdrawn request.
    intent = label["intent"]
    if (
        intent == "cancel_order"
        and ids
        and not engine.cancellation_requested(ticket.text, engine.get_order(data.get("order_id")))
    ):
        data["activity"].append("Requested a manual check before cancelling")
        return
    final = engine.guarded_agent(ticket.text, engine.AGENT_MODEL, intent=intent, call=call)
    # A successful cancellation is separate from any model text that follows it.
    # If the last provider call fails, display the recorded outcome separately.
    if final.needs_human and label["intent"] == "cancel_order":
        receipt = next(
            (
                s["observation"]
                for s in final.steps
                if s.get("action") == "cancel_order"
                and s["observation"].get("ok") is True
                and s["observation"].get("order_id") == data["order_id"]
            ),
            None,
        )
        if receipt:
            data["order_cancelled"] = True
    for step in final.steps:
        if "error" not in step["observation"] and isinstance(step["action"], str):
            description = TOOL_ACTIVITY.get(step["action"])
            if description:
                data["activity"].append(description)
    verified = not final.needs_human and final.action != "ASK_ORDER_ID" and final.decided_by == "ai"
    data.update(
        action=final.action,
        reply=final.reply,
        needs_human=final.needs_human,
        verified=verified,
        error=failure_code(final.decided_by),
    )
    if verified:
        data["activity"].append("Checked the reply against order records and policy")
    elif final.action == "ASK_ORDER_ID":
        data["activity"].append("Requested an order ID")


@app.post("/api/desk")
def resolve(ticket: Ticket, request: Request):
    if not request.state.owner:
        delay = guest_wait(request)
        if delay:
            return JSONResponse(
                {"error": "rate_limited"}, status_code=429, headers={"Retry-After": str(delay)}
            )
    data = dict(
        request_id=request.state.request_id,
        intent="OTHER",
        confidence="low",
        action="ESCALATE",
        reply=engine.HOLDING_REPLY,
        needs_human=True,
        verified=False,
        activity=[],
        order_id=None,
        error=None,
    )
    try:
        with (
            scenario(),
            OpenAI(
                api_key=os.getenv("GROQ_API_KEY"),
                base_url=engine.GROQ_BASE_URL,
                timeout=8.0,
                max_retries=0,
            ) as client,
        ):
            analyse(ticket, data, groq_caller(client, time.monotonic() + 30))
    except Exception as err:
        # No exception messages, customer content or raw model traces are returned or logged.
        data.update(
            action="ESCALATE",
            reply=engine.HOLDING_REPLY,
            needs_human=True,
            verified=False,
            error="busy" if isinstance(err, BlockingIOError) else "service_unavailable",
        )
    if data["needs_human"]:
        data["activity"].append("Flagged for human review")
    return data
