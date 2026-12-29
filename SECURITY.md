# Privacy and security

TicketSense is a demonstration with six fictional orders. Use invented messages. Keep real customer details, passwords, payment information and API keys out of the ticket form.

## What leaves the browser

- The browser stores the inbox and edits in tab-scoped session storage. **Settings → Reset inbox** clears those edits.
- The browser submits the ticket ID and message to the API. The classifier receives the message through Groq. An eligible ticket can also send the message, tool results and the matching fictional order to the agent through Groq.
- Optional customer name and subject fields stay in the browser. Anything typed inside the message itself can reach the provider.
- The response includes a short activity list. It omits raw model responses, full tool traces and provider exception text. Hosting and model providers may retain their own logs.

The application never sends customer email, updates a merchant account or transfers money. Each analysis starts from the same order snapshot.

## Local development

Use `python -m ticketsense` after [building the inbox](README.md#run-locally). The local launcher binds to loopback. It accepts a Groq key through a hidden prompt or the server environment and generates a fresh session secret if needed. Enter no key to use manual replies.

Keep credentials out of source files, notebook outputs, browser storage, screenshots and build logs. Never use a `VITE_` prefix for server secrets. No live credential is required to run CI.

## Hosted configuration

| Server variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Authenticates model requests from the Python service. |
| `TICKETSENSE_ACCESS_HASH` | Signs temporary sessions and verifies owner access. Handle this value as a secret. |

Use the host’s encrypted secret settings and separate values for each installation. An independent instance can generate a random 32-byte signing value with a secure secret manager. For an independent deployment, review the permitted hostnames in `inbox_request` and replace them with your own. The original deployment uses the two Vercel aliases in the released source.

The inbox uses same-origin requests and a signed, HTTP-only visitor cookie. Hosted cookies require HTTPS. Visitor limits are six analyses per minute and 24 per hour per worker and client address. Limits reset on worker restart and do not apply across all instances as one shared budget. Restrict access and add a shared rate limiter before connecting any real service or paid provider account.

## Reporting a concern

Use [GitHub’s private vulnerability report form](https://github.com/KarthikRamesh9149/TicketSense/security/advisories/new). Include the affected path, steps with fictional input and the expected outcome. Omit credentials and personal data. Revoke an exposed credential with its provider before investigating further.
