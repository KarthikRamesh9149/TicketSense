# Privacy and security

TicketSense is a demonstration with fictional orders. Use invented messages. Keep real customer details, passwords, payment data and API keys out of the ticket form.

## Data flow

- The browser keeps tickets and edits in tab-scoped session storage. Use **Settings → Reset inbox** to clear your changes.
- In this public edition, analysis sends the message to the server. The classifier receives the message. A supported request can also send the message and the demo order’s status, age since delivery, amount and refund state to Groq.
- The optional customer name and subject fields stay in the browser. Anything typed into the message itself can reach the model provider.
- A response includes a short activity list. Raw provider output and exception text stay out of the response. Hosting services and model providers may keep their own logs.

## Running an instance

Use the hidden terminal prompt or a server-side secret named `GROQ_API_KEY`. Never put it in a `VITE_` variable. The local launcher listens on loopback and serves only the built inbox and API. Keep private files out of the public asset directory.

For a hosted copy, set the production hostname through `TICKETSENSE_HOST` if the platform does not supply a Vercel hostname. Use a bare hostname without a scheme or path. Origin checks and a per-process request budget help limit accidental use. Anyone who can reach a public endpoint may consume quota. For a shared deployment, add authentication and central rate limits appropriate to the audience.

The application never sends email, updates a merchant account or transfers money. Connecting real orders would require customer authorization, auditable writes and a separate review of the data flow.

## Reporting a concern

Use **Security → Report a vulnerability** on GitHub for a private report. Include the affected path, steps using fictional data and the expected outcome. Omit credentials and personal data. If a key was disclosed, revoke it at the provider before investigating further.
