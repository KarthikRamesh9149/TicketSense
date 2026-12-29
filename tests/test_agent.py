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


@pytest.mark.parametrize(
    "reason", ["Scratch that, I still want it.", "Never mind.", "I still need it."]
)
def test_revoked_consent_blocks_both_cancellation_and_refund(reason):
    with desk.scenario():
        original = engine.get_order(PACKED)
        steps = [{"action": "get_order", "observation": original}]
        result = engine.execute_command(
            "cancel_order",
            {"order_id": PACKED},
            {PACKED},
            steps,
            f"Cancel {PACKED}. {reason}",
            "cancel_order",
        )
        assert engine.get_order(PACKED) == original
        assert "error" in result


@pytest.mark.parametrize(
    "wording", ["Please return my money", "Please reimburse me", "Give me back my money"]
)
def test_plain_language_refund_on_eligible_order(wording):
    oid = "KRT-104806"
    outputs = iter(
        [
            {"action": "get_order", "arguments": {"order_id": oid}},
            {"final": {"action": "START_REFUND", "reply": "Your order is eligible for a refund."}},
        ]
    )

    def respond(messages, model, **kwargs):
        return {"content": json.dumps(next(outputs))}

    with desk.scenario():
        result = engine.guarded_agent(f"{wording} for {oid}.", engine.LARGE, "get_refund", respond)
        assert result.action == "START_REFUND" and not result.needs_human
        assert engine.get_order(oid)["refund"] is None


@pytest.mark.parametrize(
    "claim",
    [
        "We have cancelled your order.",
        "We approved your refund.",
        "We've refunded your payment.",
        "We canceled it.",
        "We returned your money.",
        "We have paid your refund.",
    ],
)
def test_gate_requires_proof_for_active_claims(claim):
    with desk.scenario():
        record = engine.get_order("KRT-104806")
        draft = engine.AgentResult(
            action="SHARE_STATUS",
            reply=claim,
            steps=[{"action": "get_order", "observation": record}],
            observations=[record],
        )
        result = engine.gate(draft, "track_order")
        assert result.needs_human and result.action == "ESCALATE"
        assert result.reply == engine.HOLDING_REPLY


@pytest.mark.parametrize(
    "drafts",
    [
        [("CANCEL_ORDER", "Cancelled [order] for ₹99,998. It was paid on 2099-05-01.")],
        [("SHARE_STATUS", "Order is packed."), ("CANCEL_ORDER", "Cancelled.")],
    ],
)
def test_confirmed_cancellation_reports_one_receipt_without_repeating_the_write(drafts):
    outputs = iter(
        [
            {"action": "get_order", "arguments": {"order_id": PACKED}},
            {"action": "cancel_order", "arguments": {"order_id": PACKED}},
            *[{"final": {"action": action, "reply": reply}} for action, reply in drafts],
        ]
    )

    def respond(messages, model, **kwargs):
        return {"content": json.dumps(next(outputs))}

    with desk.scenario():
        result = engine.guarded_agent(REQUEST, engine.LARGE, "cancel_order", respond)
        assert result.action == "CANCEL_ORDER" and not result.needs_human
        assert sum(s["action"] == "cancel_order" for s in result.steps) == 1
        assert PACKED in result.reply and "₹1899" in result.reply and "5-7 days" in result.reply
        assert "99,998" not in result.reply and "2099" not in result.reply
        assert engine.get_order(PACKED)["refund"]["amount_inr"] == 1899


@pytest.mark.parametrize(
    "message",
    [
        "Cancel my refund request for order {id}.",
        "Cancel order {id}. No, leave it as is.",
        "I decided against cancelling order {id}.",
        "I want to cancel my return for order {id}.",
        "Cancel the pickup for order {id}.",
        "Please cancel the exchange on {id}.",
        "Cancel order {id}. Wait!",
        "Cancel my order {id}. I have decided against it.",
        "Please cancel my order’s return request for {id}.",
    ],
)
def test_withdrawal_or_wrong_request_never_changes_the_order(message):
    with desk.scenario():
        before = engine.get_order(PACKED)
        result = engine.execute_command(
            "cancel_order",
            {"order_id": PACKED},
            {PACKED},
            [{"action": "get_order", "observation": before}],
            message.format(id=PACKED),
            "cancel_order",
        )
        assert "error" in result
        assert engine.get_order(PACKED) == before and before["refund"] is None


@pytest.mark.parametrize(
    "claim",
    [
        "Your refund has been authorised.",
        "We authorized your refund.",
        "Your order is out for delivery.",
        "Your refund is on its way to your bank.",
        "The courier has picked up your order.",
        "Your order will arrive tomorrow.",
        "Your parcel is in transit.",
        "Your order is packed. Your refund is on its way.",
        "Your order has left the warehouse.",
    ],
)
def test_unobserved_shipment_and_payment_updates_are_held(claim):
    with desk.scenario():
        record = engine.get_order(PACKED)
        draft = engine.AgentResult(
            action="SHARE_STATUS",
            reply=claim,
            steps=[{"action": "get_order", "observation": record}],
            observations=[record],
        )
        result = engine.gate(draft, "track_order")
        assert result.needs_human and result.action == "ESCALATE"
        assert result.reply == engine.HOLDING_REPLY and draft.reply == claim
