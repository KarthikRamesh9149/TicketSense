"""Route one message, then compare an independent proposal with the order policy."""

from openai import APITimeoutError, RateLimitError
from pydantic import ValidationError

from .groq import AGENT, CLASSIFIER, PROPOSE, ROUTE, Predict, Proposal, Route
from .policy import (
    ASK,
    ORDERS,
    REVIEW,
    SUPPORTED,
    direct_cancellation,
    draft,
    expected_action,
    order_ids,
    public_facts,
)


def analyse(text: str, predict: Predict) -> dict:
    activity = []
    result = dict(
        intent="OTHER",
        confidence="low",
        order_id=None,
        activity=activity,
        action="ESCALATE",
        needs_human=True,
        verified=False,
        reply=REVIEW,
        error=None,
    )

    def review(error=None):
        activity.append("Flagged for human review")
        return {**result, "error": error}

    try:
        ids = order_ids(text)
        oid = next(iter(ids)) if len(ids) == 1 else None
        order = ORDERS.get(oid)
        if order:
            result["order_id"] = oid
        route = Route.model_validate_json(predict(CLASSIFIER, ROUTE, {"message": text}))
        result.update(route.model_dump())
        activity.append("Classified the request")
        if len(ids) > 1:
            return review("multiple_orders")
        if route.intent not in SUPPORTED or route.confidence == "low":
            return review()
        if not order:
            activity.append("Requested a valid order ID")
            return {**result, "action": "ASK_ORDER_ID", "reply": ASK, "needs_human": False}
        facts = public_facts(order)
        activity.append("Looked up the demo order")
        if route.intent in {"get_refund", "track_refund"}:
            activity.append("Checked the refund record")
        proposal = Proposal.model_validate_json(
            predict(AGENT, PROPOSE, {"message": text, "order": facts})
        )
        activity.append("Compared the proposed action with store policy")
        action = expected_action(route.intent, **facts)
        if proposal.intent != route.intent or action != proposal.action:
            return review("verification_failed")
        if action == "ESCALATE":
            return review()
        if action in {"START_REFUND", "CANCEL_ORDER", "OFFER_RETURN"} and not proposal.explicit:
            return review()
        if action == "CANCEL_ORDER":
            if not direct_cancellation(text):
                return review()
            activity.append("Simulated cancellation for this ticket")
        reply = draft(oid, order, route.intent, action)
        activity.append("Built the reply from the order record and policy")
        return {**result, "action": action, "reply": reply, "verified": True, "needs_human": False}
    except ValidationError:
        return review("invalid_response")
    except RateLimitError:
        return review("rate_limited")
    except (APITimeoutError, TimeoutError):
        return review("timeout")
    except Exception:
        # Avoid returning raw provider errors, which may contain request data.
        return review("provider_unavailable")
