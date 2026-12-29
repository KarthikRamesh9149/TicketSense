# How TicketSense decides

[Back to the inbox guide](../README.md) · [Try the live demo](https://ticketsense-kartly.vercel.app/)

## Same question, different answer

> Please cancel my order KRT-104802.

The [inbox](../src/main.jsx) sends the customer’s message and a ticket number. The [API](../api/desk.py) loads a fresh copy of the six [fictional orders](../api/orders.json). All delivery windows use **8 December 2026** as the reference date.

1. **Classify the request.** GPT-OSS 20B selects one of 12 intents or `OTHER`. Only high-confidence requests to track an order, cancel it, request a refund or check a refund can proceed automatically.
2. **Check the wording.** “Cancel order KRT-104802” authorises a cancellation. “Cancel my refund request for KRT-104802” refers to a refund, and “Cancel KRT-104802. No, leave it as is” withdraws consent. The tool checks the original message before it can change the order or create a refund receipt.
3. **Read the order.** GPT-OSS 120B requests `get_order`. The [agent loop](../api/_engine.py) checks the order ID, runs the tool in Python and returns the observation. The backpack is packed.
4. **Confirm the action.** A matching lookup, an explicit cancellation and an eligible status allow `cancel_order` to update this request’s copy of the order. The receipt records ₹1,899. The reply uses the store’s 5–7 day refund window.
5. **Check the draft.** The verifier checks the action, receipt and factual claims. An estimated delivery date cannot confirm a courier pickup. An empty refund record cannot confirm a payment. A handoff uses the same 24-hour response window in the instructions and in the customer reply. If a cancellation succeeded but the model failed to finish, the inbox can show the recorded cancellation while sending the wording to review.

Change the last digit to **KRT-104801**. The headphones have shipped. Cancellation is unavailable and the reply offers a return within seven days of delivery. The order remains shipped.

## What the agent can do

| Tool | Effect |
| --- | --- |
| `get_order` | Read the matching order and calculate days since delivery. |
| `track_shipment` | Read courier, tracking, shipment and delivery details. |
| `get_refund_status` | Read the existing refund record, including an explicit empty result. |
| `get_policy` | Read a named store rule. |
| `cancel_order` | Cancel a placed or packed demo order and create a simulated refund receipt for this request. |
| `handoff_to_human` | Record a simulated handoff and its reason. |

The model requests a tool with a JSON object. The application validates the tool name and arguments before running it. There are at most six agent turns. A malformed response or an unsupported claim can prompt a correction within that budget. There is one shared retry for eligible provider errors and a 30-second application deadline.

**What Verified means.** The draft passed the implemented checks, including checks for recorded identifiers, dates, amounts, cancellation evidence and refund eligibility. A model can still misread a request or promise something the desk cannot do. Read the draft before copying it. An edit clears the verification mark.

## More cases to try

| ID | Recorded state | Try this |
| --- | --- | --- |
| `KRT-104803` | Running shoes · refund processing | Ask when the refund started. The start date gives no confirmed bank credit date. |
| `KRT-104804` | Smartwatch · delivered · ₹8,999 | Request money back. The amount exceeds the automatic eligibility limit. |
| `KRT-104805` | Water bottle · placed | Ask for an address change. This requires human review. |
| `KRT-104806` | Desk lamp · delivered · ₹749 | Try “Where is my refund for KRT-104806?” and then “Please return my money for KRT-104806.” The first checks the existing record. The second asks about a new refund. |

A new refund needs a delivered order, **0 to 7 days** since delivery, an amount of **₹5,000 or less** and no existing refund. The decision reports eligibility. No money moves. For refund tracking, an explicit empty refund record must agree across two lookups. If the agent attempts to finish after a single lookup, the loop asks it to check the refund record. The verifier rejects missing or conflicting evidence.

The verifier checks the wording of the reply as well as its action. A draft such as “We approved your refund” requires supporting records even if the model labels it as a simple status update. For a successful cancellation, the agent checks the order ID, state and amount against the receipt. It then writes a confirmation directly from those records and the store policy. A receipt alone cannot establish that a bank has credited the money. The [agent tests](../tests/test_agent.py) exercise these cases without a provider key.

## API and sessions

The first-party inbox calls `GET /api/desk` with the `X-TicketSense-Client` header set to `inbox`. This returns the model names and availability for the current session. It can also set a signed, HTTP-only visitor cookie. A plain request without the inbox header can report `live: false` even when the inbox is online.

For an analysis, the browser submits a same-origin JSON `POST /api/desk` with that cookie and header. The ticket ID can contain up to 120 characters and the message up to 2,000.

```json
{
  "ticket_id": "TS-1048",
  "text": "Where is my order KRT-104801?"
}
```

The response includes a request ID, intent, confidence, action, reply, review and verification flags, order ID and readable activity. The client receives no raw model transcript. Each request has its own copy of the demo orders.

| Outcome | Meaning |
| --- | --- |
| Ask for an order ID | A supported request needs one known order. |
| Review | The request is uncertain, unsupported or spans multiple orders, or the answer could not be verified. |
| HTTP 401 | A visitor session is missing, expired or invalid. The inbox attempts to refresh it once. |
| HTTP 413 or 422 | The request is oversized or the ticket fields are invalid. |
| HTTP 429 | The visitor reached the worker’s request limit. The response includes a retry delay. |
| HTTP 503 | No provider key is configured for the server. Manual drafts are available. |

See [privacy and security](../SECURITY.md) for the data sent to Groq, session boundaries and hosting details.
