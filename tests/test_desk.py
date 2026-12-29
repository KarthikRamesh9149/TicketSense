"""Exercise the real HTTP handlers and agent with scripted SDK responses."""

import json
import secrets
from hashlib import sha256
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError

from api import desk

TOKEN = secrets.token_urlsafe(32)
OWNER = {"Authorization": "Bearer " + TOKEN}
BODY = {"ticket_id": "TS-1", "text": "Where is order KRT-104801?"}
URL = "/api/desk"


def label(intent="track_order", confidence="high"):
    return dict(intent=intent, confidence=confidence, summary="A synthetic ticket")


def step(tool="get_order", order_id="KRT-104801"):
    return {"action": tool, "arguments": {"order_id": order_id}}


def final(action="SHARE_STATUS", reply="Order KRT-104801 has shipped."):
    return {"final": {"action": action, "reply": reply}}


def rate_error(seconds):
    return RateLimitError(
        "no-echo-canary",
        body=None,
        response=httpx.Response(
            429,
            request=httpx.Request("POST", "https://example.invalid"),
            headers={"retry-after": str(seconds)},
        ),
    )


@pytest.fixture
def offline(monkeypatch):
    calls, replies, waits = [], [], []
    monkeypatch.setattr(desk, "guest_usage", {})
    env = {
        "GROQ_API_KEY": secrets.token_urlsafe(24),
        "TICKETSENSE_ACCESS_HASH": sha256(TOKEN.encode()).hexdigest(),
    }

    class MockAI:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            assert kwargs["base_url"] == "https://api.groq.com/openai/v1"
            self.chat = SimpleNamespace(completions=self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def create(self, **kwargs):
            calls.append(kwargs)
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            content = reply if isinstance(reply, str) else json.dumps(reply)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    monkeypatch.setattr(desk, "OpenAI", MockAI)
    monkeypatch.setattr(desk, "os", SimpleNamespace(getenv=env.get))
    monkeypatch.setattr(
        desk,
        "time",
        SimpleNamespace(time=lambda: 1800000000, monotonic=lambda: 10, sleep=waits.append),
    )
    with TestClient(desk.app) as client:
        yield SimpleNamespace(http=client, calls=calls, replies=replies, env=env, waits=waits)
    assert not desk.engine.DB


def post(offline, body=BODY):
    response = offline.http.post(URL, headers=OWNER, json=body)
    assert response.status_code == 200
    data = response.json()
    assert response.headers["X-Request-ID"] == data["request_id"]
    assert "no-store" in response.headers["Cache-Control"]
    for forbidden in ["no-echo-canary", offline.env["GROQ_API_KEY"], TOKEN]:
        assert forbidden not in response.text
    assert "customer" not in data and "messages" not in data
    return data


def test_status_is_read_only_and_access_scoped(offline):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert offline.http.get(path).status_code == 404
    for headers, expected in (
        ({}, False),
        (OWNER, True),
        ({"Authorization": "Bearer wrong"}, False),
    ):
        response = offline.http.get(URL, headers=headers)
        assert response.json() == {
            "status": "ok",
            "live": expected,
            "classifier": desk.engine.CHOSEN_MODEL,
            "agent": desk.engine.LARGE,
        }
        assert "no-store" in response.headers["Cache-Control"]
        assert set(response.headers["Vary"].split(", ")) == {"Authorization", "Cookie"}
    del offline.env["GROQ_API_KEY"]
    assert not offline.http.get(URL, headers=OWNER).json()["live"]
    assert offline.http.post(URL, headers=OWNER, json=BODY).status_code == 503
    assert not offline.calls


def test_bearer_required_before_validation(offline):
    for headers in ({}, {"Authorization": "Basic " + TOKEN}, {"Authorization": "Bearer other"}):
        response = offline.http.post(URL, headers=headers, json={"text": "no-echo-canary"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert "no-echo-canary" not in response.text
    del offline.env["TICKETSENSE_ACCESS_HASH"]
    assert offline.http.post(URL, headers=OWNER, json=BODY).status_code == 401
    assert not offline.calls


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": ""},
        {"text": "\t "},
        {"text": 4},
        {"text": "x" * 2001},
        {"text": "no-echo-canary", "model": "other"},
    ],
)
def test_invalid_ticket_rejected_without_echo(offline, payload):
    response = offline.http.post(URL, headers=OWNER, json=dict(ticket_id="TS1", **payload))
    assert response.status_code == 422
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    assert "no-echo-canary" not in response.text
    assert not offline.calls


def test_verified_route_uses_the_shared_models_and_has_no_raw_trace(offline):
    offline.replies.extend([label(), step(), final()])
    result = post(offline)
    assert result["action"] == "SHARE_STATUS" and not result["needs_human"]
    assert result["order_id"] == "KRT-104801" and result["verified"] and result["error"] is None
    assert len(result["activity"]) == 3
    assert "Priya" not in str(result)
    assert [c["model"] for c in offline.calls] == [
        desk.engine.CHOSEN_MODEL,
        desk.engine.LARGE,
        desk.engine.LARGE,
    ]
    assert all(0 < c["timeout"] <= 8 for c in offline.calls)


@pytest.mark.parametrize(
    "reply,code",
    [
        (label("OTHER"), None),
        (label("delivery_period"), None),
        (label(confidence="low"), None),
        ("invalid", "invalid_response"),
        (RuntimeError("no-echo-canary"), "provider_unavailable"),
        (rate_error(900), "rate_limited"),
    ],
)
def test_safe_manual_routes(offline, reply, code):
    offline.replies.append(reply)
    data = post(offline)
    assert data["needs_human"] and not data["verified"]
    assert data["action"] == "ESCALATE" and data["error"] == code
    assert data["reply"] == desk.engine.HOLDING_REPLY
    assert len(offline.calls) == 1 and not offline.waits


def test_short_retry_once_then_handoff(offline):
    offline.replies.extend([rate_error(1), label(), rate_error(1)])
    data = post(offline)
    assert data["error"] == "rate_limited" and not data["verified"]
    assert data["needs_human"] and data["reply"] == desk.engine.HOLDING_REPLY
    assert len(offline.calls) == 3 and offline.waits == [1.0]


def test_gate_blocks_a_fabricated_value(offline):
    offline.replies.extend([label(), step(), final(reply="Order KRT-104801 costs ₹98888.")])
    data = post(offline)
    assert data["needs_human"] and not data["verified"] and data["error"] == "verification_failed"
    assert data["reply"] == desk.engine.HOLDING_REPLY


def test_order_mutations_are_scoped_to_a_single_scenario(offline):
    oid = "KRT-104802"
    ids = []
    for i in range(2):
        offline.replies.extend(
            [
                label("cancel_order"),
                step(order_id=oid),
                step("cancel_order", oid),
                final("CANCEL_ORDER", f"Order {oid} was cancelled."),
            ]
        )
        data = post(offline, {"ticket_id": str(i), "text": f"Please cancel my order {oid}"})
        ids.append(data["request_id"])
        assert data["action"] == "CANCEL_ORDER" and data["verified"]
        assert not desk.engine.DB
    assert ids[0] != ids[1]


@pytest.mark.parametrize("text", ["Where is order KRT-999999?", "Where is my order?"])
def test_unknown_or_absent_order_is_never_verified(offline, text):
    offline.replies.extend(
        [label()]
        + ([step(order_id="KRT-999999")] if "999999" in text else [])
        + [final("ASK_ORDER_ID", "Not used")]
    )
    result = post(offline, {"ticket_id": "unknown", "text": text})
    assert result["order_id"] is None and result["action"] == "ASK_ORDER_ID"
    assert result["reply"] == desk.engine.ASK_ID_REPLY and not result["verified"]


WEB = "https://ticketsense-kartly.vercel.app"
INBOX = {"X-TicketSense-Client": "inbox", "Sec-Fetch-Site": "same-origin"}
SEND = {**INBOX, "Origin": WEB}


def test_public_inbox_is_live_without_an_owner_code(offline):
    c = offline.http
    assert c.post(WEB + URL, headers=SEND, json=BODY).status_code == 401
    start = c.get(WEB + URL, headers=INBOX)
    assert start.json()["live"] and not start.json()["owner"]
    assert "httponly" in start.headers["set-cookie"].lower()
    assert "secure" in start.headers["set-cookie"].lower()
    assert not c.get(WEB + URL).json()["live"]
    assert c.post(WEB + URL, json=BODY).status_code == 401
    assert (
        c.post(WEB + URL, headers={**SEND, "Authorization": "Bearer wrong"}, json=BODY).status_code
        == 401
    )
    assert (
        c.post(
            WEB + URL, headers={**SEND, "Origin": "https://other.example"}, json=BODY
        ).status_code
        == 401
    )
    assert (
        c.post(WEB + URL, headers={**SEND, "Sec-Fetch-Site": "cross-site"}, json=BODY).status_code
        == 401
    )
    assert c.post(WEB + URL, headers=SEND, json={**BODY, "model": "fake"}).status_code == 422
    assert not offline.calls
    offline.replies.extend([label(), step(), final()])
    r = c.post(WEB + URL, headers=SEND, json=BODY)
    assert r.status_code == 200 and r.json()["verified"] and r.json()["action"] == "SHARE_STATUS"
    assert [x["model"] for x in offline.calls] == [
        desk.engine.SMALL,
        desk.engine.LARGE,
        desk.engine.LARGE,
    ]
    assert not any(
        s in r.text for s in (offline.env["GROQ_API_KEY"], TOKEN, "messages", "Authorization")
    )
    assert c.get(WEB + URL, headers={**INBOX, **OWNER}).json()["owner"]


def test_guest_limits_reset_and_do_not_apply_to_owner(offline, monkeypatch):
    c = offline.http
    c.get(WEB + URL, headers=INBOX)
    now = [4000.0]
    monkeypatch.setattr(desk.time, "monotonic", lambda: now[0])
    for _ in range(desk.BURST):
        offline.replies.append(label("OTHER"))
        assert c.post(WEB + URL, headers=SEND, json=BODY).status_code == 200
    wait = c.post(WEB + URL, headers=SEND, json=BODY)
    assert wait.status_code == 429 and 0 < int(wait.headers["Retry-After"]) <= 61
    assert len(offline.calls) == desk.BURST
    offline.replies.extend([label("OTHER"), label("OTHER")])
    assert c.post(WEB + URL, headers=OWNER, json=BODY).status_code == 200
    now[0] += 61
    assert c.post(WEB + URL, headers=SEND, json=BODY).status_code == 200
    assert not offline.replies


@pytest.mark.parametrize(
    "text",
    ["I didn’t ask you to cancel order KRT-104802.", "What happens if I cancel order KRT-104802?"],
)
def test_questions_and_disputes_do_not_start_cancellation(offline, text):
    offline.replies.append(label("cancel_order"))
    r = post(offline, dict(ticket_id="question", text=text))
    assert r["needs_human"] and not r["verified"] and len(offline.calls) == 1
    assert not any("Cancelled" in a for a in r["activity"])


@pytest.mark.parametrize(
    "text",
    [
        "Please cancel KRT-104801. I don’t need these headphones anymore.",
        "Please cancel my order KRT-104801 because I don't need it anymore.",
        "I do not want the wireless headphones any longer, please cancel KRT-104801.",
    ],
)
def test_unwanted_shipped_item_gets_a_return_offer(offline, text):
    offline.replies.extend(
        [
            label("cancel_order"),
            step(),
            final("OFFER_RETURN", "KRT-104801 has shipped. You can return it after delivery."),
        ]
    )
    result = post(offline, dict(ticket_id="shipped", text=text))
    assert result["action"] == "OFFER_RETURN" and result["verified"]
    assert not result["needs_human"] and "return" in result["reply"].lower()
    assert "Cancelled the demo order" not in result["activity"]


@pytest.mark.parametrize("oid,event", [("KRT-104801", "shipped"), ("KRT-104806", "delivered")])
def test_return_window_runs_from_delivery_and_does_not_promise_an_arrival_date(offline, oid, event):
    offline.replies.extend(
        [
            label("cancel_order"),
            step(order_id=oid),
            final(
                "OFFER_RETURN", "You can initiate a return once it arrives within the next 7 days."
            ),
        ]
    )
    result = post(offline, dict(ticket_id="return", text=f"Please cancel {oid}."))
    assert result["action"] == "OFFER_RETURN" and result["verified"]
    assert event in result["reply"] and "within 7 days of delivery" in result["reply"]
    assert "next 7 days" not in result["reply"]


def test_cancellation_receipt_uses_the_recorded_amount_and_policy_window(offline):
    oid = "KRT-104805"
    offline.replies.extend(
        [
            label("cancel_order"),
            step(order_id=oid),
            step("cancel_order", oid),
            final("CANCEL_ORDER", "Your order has been cancelled. You will be refunded shortly."),
        ]
    )
    result = post(offline, dict(ticket_id="receipt", text=f"Please cancel {oid}."))
    assert result["verified"] and result["action"] == "CANCEL_ORDER"
    assert (
        "₹449" in result["reply"]
        and "5-7 days" in result["reply"]
        and "shortly" not in result["reply"]
    )


@pytest.mark.parametrize(
    "action,reply",
    [
        ("CANCEL_ORDER", "The order has been cancelled."),
        ("OFFER_RETURN", "Return the item within seven days."),
    ],
)
def test_standard_policy_wording_cannot_turn_a_bad_action_into_a_verified_one(
    offline, action, reply
):
    offline.replies.extend(
        [label("cancel_order"), step(order_id="KRT-104805"), final(action, reply)]
    )
    result = post(offline, dict(ticket_id="invalid", text="Cancel KRT-104805 please."))
    assert result["needs_human"] and not result["verified"]
    assert result["error"] == "verification_failed" and result["reply"] == desk.engine.HOLDING_REPLY


@pytest.mark.parametrize(
    "text",
    [
        "Please cancel KRT-104802. I don't need this backpack anymore.",
        "I don't need it any more. Please cancel my order KRT-104802.",
    ],
)
def test_unwanted_item_still_requires_a_real_cancellation_receipt(offline, text):
    oid = "KRT-104802"
    offline.replies.extend(
        [
            label("cancel_order"),
            step(order_id=oid),
            step("cancel_order", oid),
            final("CANCEL_ORDER", f"Order {oid} has been cancelled."),
        ]
    )
    result = post(offline, dict(ticket_id="packed", text=text))
    assert result["action"] == "CANCEL_ORDER" and result["verified"]
    assert result["activity"].count("Cancelled the demo order") == 1


@pytest.mark.parametrize(
    "text",
    [
        "I don't need to cancel KRT-104802 anymore.",
        "I don't want my order cancelled. Please don't cancel KRT-104802.",
        "I don’t need this backpack anymore. Do not cancel KRT-104802.",
        "I don’t need this backpack anymore. What happens if I cancel KRT-104802?",
        "I don’t need it anymore. Cancel KRT-104802 only if delivery is late.",
        "Please cancel KRT-104802. Actually, keep it.",
        "I asked to cancel KRT-104802. Actually, I don't want that anymore.",
        "Cancel KRT-104802. On second thought, I don't want it anymore.",
        "Please cancel KRT-104802. I changed my mind, leave it alone.",
        "I don't need KRT-104802 anymore.",
        "I don't want the cancellation anymore. Please keep my order KRT-104802.",
        "I don’t need it anymore. Can I still cancel KRT-104802?",
    ],
)
def test_unclear_or_withdrawn_cancellation_stays_on_review_even_if_misclassified(offline, text):
    oid = "KRT-104802"
    offline.replies.extend(
        [
            label("cancel_order"),
            step(order_id=oid),
            step("cancel_order", oid),
            final("CANCEL_ORDER", f"Order {oid} has been cancelled."),
        ]
    )
    result = post(offline, dict(ticket_id="uncertain", text=text))
    assert result["action"] == "ESCALATE" and result["needs_human"] and not result["verified"]
    assert "Cancelled the demo order" not in result["activity"]


@pytest.mark.parametrize(
    "oid,text",
    [
        (
            "KRT-104806",
            "Can you check the status of my refund for KRT-104806? I can't see a refund on my statement.",
        ),
        ("KRT-104804", "Has my refund for krt-104804 been issued yet?"),
        ("KRT-104801", "Is there a refund on file for KRT-104801?"),
    ],
)
def test_absent_refund_is_reported_from_the_order_and_refund_records(offline, oid, text):
    offline.replies.extend(
        [
            label("track_refund"),
            step(order_id=oid),
            step("get_refund_status", oid),
            final(reply=f"No refund has been issued for order {oid}."),
        ]
    )
    result = post(offline, dict(ticket_id="no-refund", text=text))
    assert result["action"] == "SHARE_STATUS" and result["verified"] and not result["needs_human"]
    assert len(offline.calls) == 4
    assert (
        result["order_id"] == oid
        and oid in result["reply"]
        and "no refund" in result["reply"].lower()
    )
    assert result["error"] is None and "Checked the refund record" in result["activity"]
    assert "Looked up the order" in result["activity"]


@pytest.mark.parametrize(
    "status",
    [
        {"error": "unavailable"},
        {"order_id": "KRT-104806"},
        {"order_id": "KRT-104803", "refund": None},
        {"order_id": "KRT-104806", "refund": {"status": "processing"}},
    ],
)
def test_missing_or_conflicting_refund_evidence_requires_review(offline, monkeypatch, status):
    monkeypatch.setitem(desk.engine.TOOLS, "get_refund_status", lambda order_id: status)
    oid = "KRT-104806"
    offline.replies.extend(
        [
            label("track_refund"),
            step(order_id=oid),
            step("get_refund_status", oid),
            final(reply="No refund on file."),
        ]
    )
    result = post(offline, dict(ticket_id="conflict", text="Where is my refund for KRT-104806?"))
    assert result["action"] == "ESCALATE" and not result["verified"] and result["needs_human"]
    assert result["error"] == "verification_failed" and result["reply"] == desk.engine.HOLDING_REPLY


def test_omitted_refund_field_is_not_evidence_that_no_refund_exists(offline, monkeypatch):
    get_order = desk.engine.get_order

    def incomplete(order_id):
        record = get_order(order_id)
        record.pop("refund", None)
        return record

    monkeypatch.setitem(desk.engine.TOOLS, "get_order", incomplete)
    oid = "KRT-104803"
    offline.replies.extend(
        [
            label("track_refund"),
            step(order_id=oid),
            step("get_refund_status", oid),
            final(reply="No refund on file."),
        ]
    )
    result = post(offline, dict(ticket_id="incomplete", text="Where is my refund for KRT-104803?"))
    assert (
        result["error"] == "verification_failed"
        and result["needs_human"]
        and not result["verified"]
    )


def test_low_confidence_does_not_trigger_a_refund_answer(offline):
    offline.replies.append(label("track_refund", confidence="low"))
    result = post(offline, dict(ticket_id="uncertain", text="What about my money for KRT-104806?"))
    assert (
        result["needs_human"]
        and not result["verified"]
        and result["reply"] == desk.engine.HOLDING_REPLY
    )


@pytest.mark.parametrize(
    "intent,oid,action,reply",
    [
        ("track_refund", "KRT-104803", "SHARE_STATUS", "The refund for KRT-104803 is processing."),
        ("get_refund", "KRT-104806", "START_REFUND", "KRT-104806 is eligible for a refund."),
        (
            "get_refund",
            "KRT-104803",
            "SHARE_STATUS",
            "The refund for KRT-104803 is already processing.",
        ),
    ],
)
def test_absent_refund_response_does_not_replace_other_refund_flows(
    offline, intent, oid, action, reply
):
    offline.replies.extend([label(intent), step(order_id=oid), final(action, reply)])
    text = "Where is my refund for " if intent == "track_refund" else "Please refund "
    result = post(offline, dict(ticket_id="refund", text=text + oid))
    assert result["verified"] and result["action"] == action and result["reply"] == reply


@pytest.mark.parametrize(
    "intent,text,estimate",
    [
        ("track_refund", "Where is my refund for KRT-104803?", "should be credited soon"),
        ("get_refund", "Please refund my order KRT-104803.", "will reach your bank tomorrow"),
        ("track_refund", "When will I get the refund for KRT-104803?", "usually takes 3 days"),
        (
            "track_refund",
            "What is the status of my refund for KRT-104803?",
            "we'll update you once it completes",
        ),
    ],
)
def test_processing_refund_does_not_predict_bank_timing(offline, intent, text, estimate):
    draft = f"Your order KRT-104803 is currently in refund processing for ₹2799. It was initiated on 2026-12-06 and {estimate}."
    offline.replies.extend([label(intent), step(order_id="KRT-104803"), final(reply=draft)])
    result = post(offline, dict(ticket_id="timing", text=text))
    assert result["verified"] and result["action"] == "SHARE_STATUS"
    assert estimate not in result["reply"] and "no confirmed credit date" in result["reply"].lower()
    assert all(
        detail in result["reply"] for detail in ["KRT-104803", "processing", "₹2799", "2026-12-06"]
    )


@pytest.mark.parametrize(
    "text,action",
    [
        ("Where is my refund?", "ASK_ORDER_ID"),
        ("Where is my refund for KRT-999999?", "ASK_ORDER_ID"),
        ("Where are my refunds for KRT-104804 and KRT-104806?", "ESCALATE"),
    ],
)
def test_no_definitive_refund_status_without_one_known_order(offline, text, action):
    offline.replies.append(label("track_refund"))
    if "999999" in text:
        offline.replies.append(step(order_id="KRT-999999"))
    offline.replies.append(final("ASK_ORDER_ID", "Which order?"))
    result = post(offline, dict(ticket_id="which-order", text=text))
    assert result["action"] == action and not result["verified"] and result["order_id"] is None


@pytest.mark.parametrize(
    "phrase",
    ["Your order has shipped.", "Your refund is ₹  98,765.", "The order amount is ₹5,000."],
)
def test_extra_site_checks_block_unfounded_facts(offline, phrase):
    oid = "KRT-104805"
    offline.replies.extend(
        [
            label(),
            step(order_id=oid),
            {"action": "get_policy", "arguments": {"topic": "refund"}},
            final(reply=phrase),
        ]
    )
    d = post(offline, dict(ticket_id="facts", text="Track my order " + oid))
    assert d["error"] == "verification_failed" and d["needs_human"] and not d["verified"]


def test_concurrent_inbox_orders_are_independent():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    ready = Barrier(2)

    def request(cancel):
        with desk.scenario():
            if cancel:
                assert desk.engine.cancel_order("KRT-104802")["ok"]
            ready.wait(5)
            return desk.engine.get_order("KRT-104802")["status"]

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(request, [True, False])) == ["cancelled", "packed"]
    assert not desk.engine.DB


def test_missing_refund_requires_the_second_tool_observation(offline):
    oid = "KRT-104806"
    offline.replies.extend(
        [
            label("track_refund"),
            step(order_id=oid),
            final(reply="No refund on file."),
            step("get_refund_status", oid),
            final(reply="No refund on file."),
        ]
    )
    response = post(offline, dict(ticket_id="check-twice", text=f"Where is my refund for {oid}?"))
    assert response["verified"] and response["action"] == "SHARE_STATUS"
    assert "no refund on record" in response["reply"].lower()
    assert len(offline.calls) == 5
    assert response["activity"].count("Checked the refund record") == 1


def test_after_cancellation_a_provider_failure_keeps_the_receipt_visible(offline):
    oid = "KRT-104802"
    offline.replies.extend(
        [
            label("cancel_order"),
            step(order_id=oid),
            step("cancel_order", oid),
            RuntimeError("no-echo-canary"),
        ]
    )
    response = post(offline, dict(ticket_id="receipt", text=f"Please cancel order {oid}."))
    assert response["order_cancelled"] and response["needs_human"]
    assert not response["verified"]
    assert response["activity"].count("Cancelled the demo order") == 1
    # The verifier rejects a fallback draft that omits the recorded cancellation.
    assert response["error"] == "verification_failed"
    assert response["reply"] == desk.engine.HOLDING_REPLY


def test_cancellation_without_an_order_number_asks_for_one(offline):
    offline.replies.extend([label("cancel_order"), final("ASK_ORDER_ID", "Order number?")])
    data = post(offline, {"ticket_id": "missing-id", "text": "Please cancel my order."})
    assert data["action"] == "ASK_ORDER_ID" and not data["verified"]
    assert not data.get("order_cancelled") and data["order_id"] is None


@pytest.mark.parametrize(
    "text",
    [
        "Cancel my refund request for order KRT-104802.",
        "Cancel order KRT-104802. No, leave it as is.",
        "I decided against cancelling order KRT-104802.",
        "I want to cancel my return for order KRT-104802.",
    ],
)
def test_non_order_or_withdrawn_request_stops_before_an_order_write(offline, text):
    offline.replies.append(label("cancel_order"))
    data = post(offline, {"ticket_id": "withdrawal", "text": text})
    assert data["action"] == "ESCALATE" and data["needs_human"] and not data["verified"]
    assert "24 hours" in data["reply"] and len(offline.calls) == 1
    assert "Cancelled the demo order" not in data["activity"] and not data.get("order_cancelled")
