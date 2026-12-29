"""Run production tools, verification and local visitor sessions without a provider."""

import json
import os
import secrets
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import desk
from api.desk import engine
from ticketsense import __main__ as launcher

PACKED = "KRT-104802"
SHIPPED = "KRT-104801"
REQUEST = f"Cancel my order {PACKED}."
MESSAGE = "Where is my order?"
LOCAL = "http://127.0.0.1:8451"
INBOX = {"X-TicketSense-Client": "inbox"}


def test_tool_loop_observes_the_receipt_before_verification():
    expected = [
        {"action": "get_order", "arguments": {"order_id": PACKED}},
        {"action": "cancel_order", "arguments": {"order_id": PACKED}},
        {"final": {"action": "CANCEL_ORDER", "reply": f"Order {PACKED} has been cancelled."}},
    ]
    snapshots = []

    def respond(messages, model, **kwargs):
        assert model == engine.LARGE
        snapshots.append(messages[-1]["content"])
        return {"content": json.dumps(expected.pop(0))}

    with desk.scenario():
        result = engine.guarded_agent(REQUEST, engine.LARGE, "cancel_order", respond)
        assert not result.needs_human
        assert result.action == "CANCEL_ORDER"
        assert not expected
        assert '"status": "packed"' in snapshots[1]
        assert '"refund_amount_inr": 1899' in snapshots[2]
        assert engine.get_order(PACKED)["status"] == "cancelled"
        assert engine.cancel_order(PACKED)["ok"] is False
    with desk.scenario():
        assert engine.get_order(PACKED)["status"] == "packed"


def test_unreadable_agent_output_has_a_finite_budget():
    attempts = []

    def respond(messages, model, **kwargs):
        attempts.append(messages[-1]["content"])
        return {"content": "not a command"}

    with desk.scenario():
        result = engine.run_agent(REQUEST, engine.LARGE, call=respond, intent="cancel_order")
        assert result.action == "ESCALATE" and result.needs_human
        assert len(attempts) == 6
        assert engine.get_order(PACKED)["status"] == "packed"


@pytest.mark.parametrize(
    "command,args,previous,text,intent",
    [
        ("cancel_order", {"order_id": PACKED}, False, REQUEST, "cancel_order"),
        ("cancel_order", {"order_id": SHIPPED}, True, REQUEST, "cancel_order"),
        ("cancel_order", {"order_id": PACKED}, True, REQUEST, "track_order"),
        ("cancel_order", {"order_id": PACKED}, True, "Do not cancel it.", "cancel_order"),
        ("cancel_order", {"order_id": PACKED, "extra": 1}, True, REQUEST, "cancel_order"),
        ("send_email", {}, False, REQUEST, "cancel_order"),
    ],
)
def test_disallowed_commands_leave_records_unchanged(command, args, previous, text, intent):
    with desk.scenario():
        original = engine.get_order(PACKED)
        steps = [{"action": "get_order", "observation": original}] if previous else []
        result = engine.execute_command(command, args, {PACKED}, steps, text, intent)
        assert "error" in result
        assert engine.get_order(PACKED) == original


@pytest.mark.parametrize(
    "reply",
    [
        f"Order {SHIPPED} shipped on 2026-12-08.",
        f"Order {SHIPPED} was delivered.",
        "Track your order using TRK000000000.",
        f"Your order {SHIPPED} costs ₹3,499.50.",
        "Your order is on the way to [city].",
        "Your refund has been credited.",
    ],
)
def test_verifier_uses_observed_facts(reply):
    with desk.scenario():
        record = engine.get_order(SHIPPED)
        result = engine.AgentResult(
            action="SHARE_STATUS",
            reply=reply,
            steps=[{"action": "get_order", "observation": record}],
            observations=[record],
        )
        checked = engine.gate(result, "track_order")
        assert checked.needs_human and checked.reply == engine.HOLDING_REPLY


@pytest.mark.parametrize("has_key", [True, False])
def test_local_launcher_uses_the_visitor_session(monkeypatch, has_key):
    monkeypatch.delenv("TICKETSENSE_ACCESS_HASH", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(
        launcher, "sys", SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: False))
    )
    if has_key:
        monkeypatch.setenv("GROQ_API_KEY", secrets.token_hex(24))
    launcher.configure_session()
    signing_value = os.environ["TICKETSENSE_ACCESS_HASH"]
    try:
        with TestClient(desk.app, base_url=LOCAL, headers=INBOX) as client:
            response = client.get("/api/desk")
            assert response.json()["live"] is has_key
            assert not response.json()["owner"]
            assert "httponly" in response.headers["set-cookie"].lower()
            assert signing_value not in response.text
            assert signing_value not in response.headers["set-cookie"]
            if has_key:
                # Invalid input stops before inference but after session verification.
                result = client.post("/api/desk", headers={"Origin": LOCAL}, json={"text": MESSAGE})
                assert result.status_code == 422
            else:
                result = client.post(
                    "/api/desk",
                    headers={"Origin": LOCAL},
                    json={"ticket_id": "TS-1", "text": MESSAGE},
                )
                assert result.status_code == 503
    finally:
        os.environ.pop("TICKETSENSE_ACCESS_HASH", None)
