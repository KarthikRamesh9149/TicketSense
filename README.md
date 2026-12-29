[![TicketSense • AI replies checked against order records](docs/cover.svg)](https://ticketsense-kartly.vercel.app/)

<p align="center">
  <strong><a href="https://ticketsense-kartly.vercel.app/">Open the live demo ↗</a></strong>
  &nbsp; · &nbsp; <a href="#try-two-tickets">Try two tickets</a>
  &nbsp; · &nbsp; <a href="#run-locally">Run locally</a>
  &nbsp; · &nbsp; <a href="docs/decisions.md">Decision guide</a>
  &nbsp; · &nbsp; <a href="docs/mobile.png">Mobile view</a>
</p>

**TicketSense** helps support agents answer order questions. It puts the customer’s message, order timeline and suggested reply side by side. Open **Agent activity** to see what was checked, then edit the draft, mark the ticket resolved or send it to the review queue.

[![TicketSense inbox showing a shipped pair of headphones, the carrier and tracking number in a verified draft, and the order timeline](docs/inbox.png)](https://ticketsense-kartly.vercel.app/)

## Try two tickets

Open the [order desk](https://ticketsense-kartly.vercel.app/), choose **New ticket**, paste either message and select **Analyse with AI**. Change just the last digit to see why the order record matters.

| Customer message | What the desk should do |
| --- | --- |
| `Please cancel my order KRT-104802.` | The backpack is packed. Show the simulated cancellation and refund window. |
| `Please cancel my order KRT-104801.` | The headphones have shipped. Offer a return within seven days of delivery. |

For a third case, try `Where is my refund for KRT-104803?` The running shoes have a refund in progress. The record gives a start date, so a bank credit date should stay out of the reply.

> [!NOTE]
> No sign-in is needed. The demo uses six fictional orders and a shared Groq allowance. Use invented messages only. Each analysis starts from the same order snapshot. Resolving a ticket updates this tab without sending a message or moving money.

## How a reply earns its checkmark

| Stage | What happens in this repository |
| --- | --- |
| **Route** | GPT-OSS 20B identifies the request. Ambiguous and unsupported requests go to review. |
| **Look up** | Python matches one order ID. If the ID is missing or unknown, the desk asks for it. |
| **Decide** | GPT-OSS 120B proposes an action from a small set. Python independently applies the shipping, cancellation and refund rules. |
| **Draft** | When the decisions agree, the desk fills the draft with recorded facts. An edit removes the verified mark. |

The [decision guide](docs/decisions.md) walks through the rules, request format and failure cases. The [policy](ticketsense/policy.py), [model interface](ticketsense/groq.py) and [orchestration](ticketsense/service.py) are separate so you can inspect each decision.

**Scope.** This is the runnable public edition of the Kartly inbox. The hosted demo uses a tool-calling agent. This edition uses a bounded two-model flow and builds replies from templates. They share the interface, six example orders and store policy. Exact wording can differ. The assessment notebook and evaluation data stay separate.

## Run locally

Use **Python 3.12** and **Node.js 24**. From a terminal on macOS or Linux, run the following.

```bash
git clone https://github.com/KarthikRamesh9149/TicketSense.git
cd TicketSense
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts
npm run build
python -m ticketsense
```

Open [127.0.0.1:8451](http://127.0.0.1:8451). The launcher accepts a [Groq key](https://console.groq.com/keys) at a hidden terminal prompt. Press **Enter** to explore the inbox and write manual replies without a key. A server process can also read `GROQ_API_KEY` from its environment. Keep keys out of browser settings and frontend builds.

<details>
<summary><strong>Windows and frontend development</strong></summary>

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell. Use the same install, build and launch commands above.

For hot reload, keep the Python server running and start `npm run dev` in a second terminal. Vite proxies `/api` to the loopback server.

</details>

## Check the build

[![API, inbox and accessibility checks](https://github.com/KarthikRamesh9149/TicketSense/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/KarthikRamesh9149/TicketSense/actions/workflows/checks.yml)

With the environment active and npm dependencies installed, run the same checks as CI.

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install --only-shell chromium
ruff check .
ruff format --check .
npm run check
npm run build
python -m pytest -q
```

The [API tests](tests/test_desk.py) exercise policy boundaries, withdrawn requests, malformed responses and provider failures. The [browser tests](tests/test_inbox.py) check desktop and mobile layouts, editing, quota recovery and accessibility with axe. Both suites use controlled responses and need no API key.

---

Built by [Karthik Ramesh](https://github.com/KarthikRamesh9149) · [Live demo](https://ticketsense-kartly.vercel.app/) · [Privacy and security](SECURITY.md)
