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

| Stage | What happens on the server |
| --- | --- |
| **Classify** | GPT-OSS 20B identifies the intent and confidence. Low-confidence and unsupported requests go to a person. |
| **Look up** | GPT-OSS 120B can request one of six tools per step. Python checks the command and supplies the observation. The agent has up to six steps to reach a decision. |
| **Act** | A cancellation requires an explicit request, a matching lookup and a placed or packed order. Only a successful tool receipt confirms it. |
| **Verify** | Python checks the action and draft against observed IDs, dates, amounts and policy. Failed checks send the ticket to review. Editing the draft clears the checkmark. |

The [decision guide](docs/decisions.md) follows a ticket through the [FastAPI handler](api/desk.py), [agent and tools](api/_engine.py) and [React inbox](src/main.jsx). To report that no refund exists, the agent must check both the order and its refund record. If those records disagree, the verifier sends the ticket to review.

**About this release.** All 14 application files match the source snapshot of the [live demo](https://ticketsense-kartly.vercel.app/). The [checksums](docs/production.sha256) cover the model prompts, tools, verifier, web interface, demo orders and deployment configuration. Credentials and assessment files stay outside the repository. Model responses can vary between runs.

<details>
<summary><strong>Verify the agent against the assessment notebook</strong></summary>

The notebook and the live app share the classifier, prompts, six tools, agent loop and verifier. The notebook also contains the evaluation and saved outputs. The web app adds visitor sessions, a request budget and an inbox with six fictional orders.

If you have the separately supplied notebook, run this command from the repository root. It reconstructs the inference code in memory and compares every byte with [api/_engine.py](api/_engine.py). It also checks the saved prompt and model choices. The [checker](tools/export_engine.py) runs offline, never executes notebook cells and leaves both files unchanged.

```bash
python tools/export_engine.py "/path/to/TicketSense_Assignment.ipynb"
```

</details>

## Run locally

Use **Python 3.12** and **Node.js 24**. From a terminal on macOS or Linux, run the following.

```bash
git clone https://github.com/KarthikRamesh9149/TicketSense.git
cd TicketSense
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-local.txt
npm ci --ignore-scripts
npm run build
python -m ticketsense
```

Open [127.0.0.1:8451](http://127.0.0.1:8451). The launcher accepts a [Groq key](https://console.groq.com/keys) at a hidden terminal prompt. Press **Enter** to explore the inbox and write manual replies without a key. The server can also read `GROQ_API_KEY` from its environment. The launcher generates a temporary session secret automatically. Keep keys out of browser settings and frontend builds.

<details>
<summary><strong>Windows and frontend development</strong></summary>

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell. Use the same install, build and launch commands above.

For hot reload, keep the Python server running and start `npm run dev` in a second terminal. Vite proxies `/api` to the loopback server.

</details>

## Check the build

[![API, inbox and accessibility checks](https://github.com/KarthikRamesh9149/TicketSense/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/KarthikRamesh9149/TicketSense/actions/workflows/checks.yml)

With the environment active and npm dependencies installed, run the checks below. The first command verifies the local source against the recorded release. On Linux you can also use `sha256sum -c docs/production.sha256`.

```bash
shasum -a 256 -c docs/production.sha256
python -m pip install -r requirements-dev.txt
python -m playwright install --only-shell chromium
ruff check .
ruff format --check .
./node_modules/.bin/prettier --check src index.html vite.config.js vercel.json api/orders.json
npm run build
python -m pytest -q
```

The [agent tests](tests/test_agent.py) exercise tool permissions, cancellation receipts and claim verification. The [API tests](tests/test_desk.py) cover withdrawn requests, visitor sessions, malformed responses and provider failures. The [browser tests](tests/test_inbox.py) check desktop and mobile layouts, editing, quota recovery and accessibility with axe. The tests use controlled responses and need no API key.

---

Built by [Karthik Ramesh](https://github.com/KarthikRamesh9149) · [Live demo](https://ticketsense-kartly.vercel.app/) · [Privacy and security](SECURITY.md)
