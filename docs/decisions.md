# How TicketSense decides

[Back to the inbox guide](../README.md) · [Try the live demo](https://ticketsense-kartly.vercel.app/)

The public edition uses a fixed snapshot of **8 December 2026**. A refund request will have the same age tomorrow as it does today. That makes policy boundaries reproducible.

## One ticket, two independent checks

Consider the message **“Please cancel my order KRT-104801.”**

1. The classifier returns an intent and confidence. The service can handle order tracking, cancellation, new refunds and refund tracking. Other intents and low-confidence predictions go to a person.
2. The service finds the headphones in the [demo records](../ticketsense/orders.json). Their dispatch date is 5 December. They have already shipped.
3. The second model reads the message and four facts about the order. It proposes an intent, an action and whether the request was explicit. The server computes the permitted action separately.
4. Both must agree on the intent and the return offer. The reply explains that cancellation is unavailable after dispatch and that the return window starts at delivery. A conflicting proposal goes to review.

The model contracts reject extra fields. In particular, a model cannot override the order record by supplying a new amount, a different order ID or its own customer-facing text. The two models can still misunderstand a request in the same way. A support agent should read the original message before accepting a draft.

## Cases to explore

| ID | Item | Recorded state | Example |
| --- | --- | --- | --- |
| `KRT-104801` | Headphones | Shipped | Ask for tracking. Compare the carrier and ETA with the timeline. |
| `KRT-104802` | Backpack | Packed | Request cancellation, then try withdrawing the request. |
| `KRT-104803` | Running shoes | Delivered, refund processing | Check the refund status. A second request should show the existing refund. |
| `KRT-104804` | Smartwatch | Delivered, ₹8,999 | Ask for a refund. The amount exceeds the automatic eligibility limit. |
| `KRT-104805` | Water bottle | Placed | Ask for an address change. That action requires review. |
| `KRT-104806` | Desk lamp | Delivered, ₹749 | Request money back. The order is eligible under the seven-day rule. |

For a new refund, the order must be delivered, the elapsed time must be **0 to 7 days inclusive**, the value must be **₹5,000 or less**, and there must be no prior refund. Eligibility never transfers funds. A simulated cancellation affects the displayed result for that ticket. It leaves the original records untouched.

## Browser and server

The React inbox stores tickets, edits and drafts in session storage. Resetting the inbox clears that working state. The server has no customer database connection. Every analysis reads the same six records.

- `GET /api/desk` returns service status, whether a provider key is configured, and the model names. It makes no model request.
- `POST /api/desk` accepts the inbox’s same-origin JSON request with the `X-TicketSense-Client` header set to `inbox`. The only accepted fields are `ticket_id` and `text`. The message limit is 2,000 characters.
- `X-Request-ID` identifies the request. The response contains the action, reply, review flag, verification flag, order ID and a list of activity descriptions.

A typical request from the inbox looks like this.

```json
{
  "ticket_id": "TS-1048",
  "text": "Where is my order KRT-104801?"
}
```

| Condition | Behaviour |
| --- | --- |
| Missing or unknown order ID on a supported request | Ask for the order ID. |
| Multiple orders, uncertain intent or unsupported action | Route to review. |
| Invalid model output, timeout or conflicting actions | Withhold verification. Keep the ticket available for review. |
| Bad input, oversized body or unsupported content type | Reject the request before model inference. |
| Local request budget reached | Return HTTP 429 with a retry delay. |
| Server key missing | Manual replies remain available. Analysis returns HTTP 503. |

The worker keeps a rolling budget of six analyses per minute and 24 per hour. It resets on restart and is local to each worker. The hosted deployment has separate session and quota controls. See [security notes](../SECURITY.md) before exposing a new instance.

## Change a rule

Start with a boundary case in [the tests](../tests/test_desk.py). Update the [policy check](../ticketsense/policy.py), the [model instructions](../ticketsense/groq.py) and the [inbox policy text](../src/data.js) together. Run the API and browser suites before relying on the result.
