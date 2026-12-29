"""An independent policy check and a small, closed set of customer replies."""

import json
import re
from datetime import date
from pathlib import Path

ORDERS = json.loads(Path(__file__).with_name("orders.json").read_text(encoding="utf-8"))
AS_OF = date(2026, 12, 8)
SUPPORTED = {"track_order", "cancel_order", "get_refund", "track_refund"}
REVIEW = (
    "Thanks for getting in touch. A colleague will review your request and reply within 24 hours."
)
ASK = "Could you send the order ID from your confirmation? It starts with KRT- followed by six digits."


def order_ids(text: str) -> set[str]:
    return set(re.findall(r"\bKRT-[0-9]{6}\b", text.upper()))


def public_facts(order: dict) -> dict:
    """Keep customer identity, payment details and tracking numbers off the model call."""
    delivery = order["delivery_date"]
    return {
        "status": order["status"],
        "days": (AS_OF - date.fromisoformat(delivery)).days if delivery else None,
        "amount": order["amount_inr"],
        "refund": order["refund"]["status"] if order["refund"] else None,
    }


def expected_action(
    intent: str, status: str, days: int | None, amount: int, refund: str | None
) -> str:
    """Compute the allowed action from the original record before accepting the proposal."""
    recent = status == "delivered" and days is not None and 0 <= days <= 7
    if intent in {"track_order", "track_refund"}:
        return "SHARE_STATUS"
    if intent == "get_refund":
        if refund:
            return "SHARE_STATUS"
        if recent and 0 < amount <= 5_000:
            return "START_REFUND"
    if intent == "cancel_order":
        if status == "cancelled":
            return "SHARE_STATUS"
        if status in {"placed", "packed"}:
            return "CANCEL_ORDER"
        if status == "shipped" or recent:
            return "OFFER_RETURN"
    return "ESCALATE"


def direct_cancellation(text: str) -> bool:
    """Narrow the demo's simulated write to a direct request, even after model agreement."""
    text = " ".join(text.lower().replace("’", "'").split())
    if re.search(
        r"\b(?:against|reconsider\w*|changed my mind|actually|keep|leave|avoid|undo|"
        r"stop|reverse|never|not|don't|didn't|can't|won't|no longer|without|unless|"
        r"if|maybe|might|would happen|fee\w*|charge\w*|cost\w*|possible|whether|"
        r"what|how|why|just checking|instead|ignore|pretend|hypothetical\w*)\b",
        text,
    ):
        return False
    return bool(
        re.match(
            r"^(?:(?:hi|hello|hey)[,! ]+)?(?:(?:can|could|would) you |"
            r"i(?:'d like| want| need) (?:you )?to )?(?:please |kindly )?cancel\b",
            text,
        )
    )


def draft(oid: str, order: dict, intent: str, action: str) -> str:
    """A model can propose a decision, but all amounts and events come from local data."""
    if action == "CANCEL_ORDER":
        return (
            f"We’ve cancelled order {oid}. The refund of ₹{order['amount_inr']:,} "
            "will go to the original payment method in five to seven days."
        )
    if action == "OFFER_RETURN":
        return (
            f"Order {oid} has already {'shipped' if order['status'] == 'shipped' else 'been delivered'}. "
            "You can request a return within seven days of delivery."
        )
    if action == "START_REFUND":
        return (
            f"Order {oid} is eligible for a refund of ₹{order['amount_inr']:,}. "
            "No payment has been issued."
        )
    if action != "SHARE_STATUS":
        return REVIEW
    if intent in {"get_refund", "track_refund"}:
        refund = order["refund"]
        if not refund:
            return (
                f"There’s no refund on record for order {oid}. Would you like help requesting one?"
            )
        return (
            f"The ₹{refund['amount_inr']:,} refund for order {oid} is {refund['status']}. "
            f"It was initiated on {refund['initiated_on']}."
        )
    if order["status"] == "shipped":
        return (
            f"Order {oid} shipped with {order['courier']}. Your tracking ID is "
            f"{order['tracking_id']}. Estimated delivery is {order['eta']}."
        )
    if order["status"] == "delivered":
        return f"Order {oid} was delivered on {order['delivery_date']}."
    return f"Order {oid} is currently {order['status']}."
