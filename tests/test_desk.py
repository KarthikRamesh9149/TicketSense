"""Run through HTTP with scripted model responses. No provider credentials needed."""

import json
from collections import deque

import pytest
from fastapi.testclient import TestClient

from api.desk import app, get_provider, limiter
from ticketsense.groq import AGENT, CLASSIFIER
from ticketsense.policy import ORDERS, expected_action

HEADERS = {"Origin": "http://localhost:8451", "X-TicketSense-Client": "inbox"}
TICKET = {"ticket_id": "TS-1", "text": "Where is my order KRT-104801?"}


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    sent, answers = [], deque()

    def predict(model, instructions, data):
        sent.append((model, instructions, data))
        reply = answers.popleft()
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)

    limiter.clear()
    app.dependency_overrides[get_provider] = lambda: predict
    with TestClient(app, base_url="http://localhost:8451", headers=HEADERS) as client:
        yield client, sent, answers
    app.dependency_overrides.clear()
    limiter.clear()


def submit(desk, text, intent, action=None, explicit=True, confidence="high"):
    client, sent, answers = desk
    answers.append(dict(intent=intent, confidence=confidence))
    if action:
        answers.append(dict(intent=intent, action=action, explicit=explicit))
    response = client.post("/api/desk", json={**TICKET, "text": text})
    assert response.status_code == 200
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert "no-store" in response.headers["cache-control"]
    assert sent[0][0] == CLASSIFIER
    return response.json()


@pytest.mark.parametrize(
    "text,intent,action,phrase",
    [
        ("Track KRT-104801", "track_order", "SHARE_STATUS", "TRK527090131"),
        ("Cancel my order KRT-104802", "cancel_order", "CANCEL_ORDER", "cancelled"),
        ("Cancel KRT-104801. I don't need it anymore.", "cancel_order", "OFFER_RETURN", "return"),
        ("Please return my money for KRT-104806", "get_refund", "START_REFUND", "eligible"),
        ("Where is the refund for KRT-104803?", "track_refund", "SHARE_STATUS", "processing"),
        ("Is there a refund on KRT-104802?", "track_refund", "SHARE_STATUS", "no refund"),
        ("Refund KRT-104803", "get_refund", "SHARE_STATUS", "processing"),
    ],
)
def test_supported_requests(desk, text, intent, action, phrase):
    before = json.dumps(ORDERS)
    result = submit(desk, text, intent, action)
    assert result["action"] == action and phrase.lower() in result["reply"].lower()
    assert result["verified"] and not result["needs_human"]
    assert len(result["activity"]) >= 3
    assert json.dumps(ORDERS) == before
    assert [x[0] for x in desk[1]] == [CLASSIFIER, AGENT]
    assert not any(
        s in json.dumps(desk[1]) for s in ("customer", "payment_method", "tracking_id", "ticket_id")
    )


@pytest.mark.parametrize(
    "text",
    [
        "I've decided against cancelling KRT-104802.",
        "I changed my mind about cancelling order KRT-104802",
        "Do not cancel KRT-104802.",
        "What happens if I cancel KRT-104802?",
        "Please cancel KRT-104802. Actually keep it.",
        "What does it cost to cancel KRT-104802?",
        "I didn't ask you to cancel order KRT-104802.",
        "Is it possible to cancel KRT-104802?",
    ],
)
def test_withdrawn_and_conditional_requests(desk, text):
    result = submit(desk, text, "cancel_order", "CANCEL_ORDER")
    assert result["action"] == "ESCALATE"
    assert not result["verified"] and result["needs_human"]


@pytest.mark.parametrize(
    "intent,action,oid",
    [
        ("cancel_order", "CANCEL_ORDER", "KRT-104801"),
        ("get_refund", "START_REFUND", "KRT-104804"),
        ("track_order", "CANCEL_ORDER", "KRT-104802"),
        ("track_refund", "START_REFUND", "KRT-104806"),
        ("get_refund", "START_REFUND", "KRT-104803"),
    ],
)
def test_reject_policy_disagreements(desk, intent, action, oid):
    result = submit(desk, f"Please cancel or refund {oid}", intent, action)
    assert result["action"] == "ESCALATE" and result["needs_human"] and not result["verified"]


@pytest.mark.parametrize(
    "days,amount,eligible",
    [(0, 1, True), (7, 5000, True), (8, 5000, False), (1, 5001, False), (-1, 5000, False)],
)
def test_refund_boundaries(days, amount, eligible):
    assert (
        expected_action("get_refund", "delivered", days, amount, None) == "START_REFUND"
    ) == eligible


@pytest.mark.parametrize(
    "text,intent,confidence,action",
    [
        ("Where is it?", "track_order", "high", "ASK_ORDER_ID"),
        ("Track KRT-000000", "track_order", "high", "ASK_ORDER_ID"),
        ("Where is my order KRT-104801 or KRT-104803?", "track_order", "high", "ESCALATE"),
        ("Move this to a new address KRT-104801", "change_shipping_address", "high", "ESCALATE"),
        ("Track KRT-104801", "track_order", "low", "ESCALATE"),
    ],
)
def test_first_pass_routing(desk, text, intent, confidence, action):
    result = submit(desk, text, intent, confidence=confidence)
    assert not result["verified"] and result["action"] == action
    assert len(desk[1]) <= 1


def test_no_authorization_to_cancel(desk):
    result = submit(desk, "Cancel KRT-104802", "cancel_order", "CANCEL_ORDER", explicit=False)
    assert result["action"] == "ESCALATE"


@pytest.mark.parametrize(
    "answer",
    [
        {
            "intent": "track_order",
            "action": "SHARE_STATUS",
            "explicit": False,
            "reply": "We approved your refund.",
        },
        {"intent": "get_refund", "action": "SHARE_STATUS", "explicit": True},
        {"intent": "track_order", "action": "SEND_MONEY", "explicit": True},
        "garbage",
        TimeoutError("private-exception"),
        RuntimeError("private-exception"),
    ],
)
def test_model_output_cannot_supply_facts(desk, answer):
    client, _, answers = desk
    answers.extend([dict(intent="track_order", confidence="high"), answer])
    response = client.post("/api/desk", json=TICKET)
    data = response.json()
    assert response.status_code == 200 and data["needs_human"] and not data["verified"]
    assert data["action"] == "ESCALATE" and "24 hours" in data["reply"]
    assert "approved" not in response.text and "private-exception" not in response.text


@pytest.mark.parametrize(
    "change",
    [
        {"text": "  "},
        {"text": "x" * 2001},
        {"text": None},
        {"model": "private-field"},
        {"ticket_id": ""},
        {"orders": []},
        {"text": 123},
    ],
)
def test_validation_suppresses_payload(desk, change):
    client, sent, _ = desk
    response = client.post("/api/desk", json={**TICKET, **change})
    assert response.status_code == 422 and not sent
    assert response.json() == {
        "error": "invalid_ticket",
        "request_id": response.headers["x-request-id"],
    }


def test_unconfigured_server_and_origin_checks(desk):
    client, sent, _ = desk
    app.dependency_overrides.clear()
    assert client.get("/api/desk").json()["live"] is False
    assert client.post("/api/desk", json=TICKET).status_code == 503
    assert (
        client.post(
            "/api/desk", json=TICKET, headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/desk", json=TICKET, headers={"X-TicketSense-Client": "other"}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/desk", content=b"x" * 27000, headers={"Content-Type": "application/json"}
        ).status_code
        == 413
    )
    assert not sent


def test_rate_limit_precedes_inference(desk):
    client, sent, answers = desk
    for _ in range(6):
        answers.append(dict(intent="OTHER", confidence="low"))
        assert client.post("/api/desk", json=TICKET).status_code == 200
    response = client.post("/api/desk", json=TICKET)
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0
    assert len(sent) == 6
