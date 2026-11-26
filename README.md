# WorkFlowAI (VyaparFlow AI)

**An AI-powered workflow & customer-enquiry automation assistant for small businesses, local shops,
coaching centres and agencies.**

Final-year B.Tech CSE project: *Startup and Entrepreneurial Activity Assessment*
Meerut Institute of Technology, Meerut · Coordinator: Mr. Varun Kumar

---

## The problem it solves
Small businesses lose customers because enquiries arrive on WhatsApp, calls and walk-ins, replies are slow,
and follow-ups are forgotten. WorkFlowAI answers instantly from the business's own knowledge base,
captures the lead, and schedules follow-ups, with no spreadsheets and no manual copy-pasting.

## Features
| Area | What it does |
|---|---|
| Business profile & FAQ KB | Configure name, type, services, hours, address, tone, plus unlimited FAQs with keywords |
| Enquiry processing | Generates a reply grounded in the profile and FAQs (Claude API, or a built-in **mock engine** when no key is set) |
| Lead extraction | Pulls **name, contact (phone/email), requirement, urgency**; merges repeat enquiries from the same contact |
| Workflow automation | Priority-based follow-up reminders (high = 1 h, medium = 24 h, low = 72 h), a "collect contact" task when none was given, and auto-dismissal of reminders when a lead is Won/Lost |
| Dashboard | Metrics (leads, new today, high urgency, pending/overdue reminders, conversion), 7-day enquiry chart, pipeline, upcoming reminders |
| Leads & reminders UI | Search, filter, inline status/urgency update, edit dialog, manual lead creation, reminder done/dismiss/reopen/delete |

## Architecture
```
Browser (HTML/CSS/JS)  ->  FastAPI (/api/*)  ->  services (AI, extraction, workflow)  ->  SQLite
                                  |
                                  +-> Anthropic Messages API (optional; falls back to mock mode)
```
The AI call and lead extraction run **outside** any open database transaction. Any AI error (network, bad
key, rate limit) silently falls back to the mock engine, so the app never fails to answer.

## Installation
Requirements: **Python 3.9+** (no Node.js needed).

```bash
git clone <your-repo-url> workflowai
cd workflowai

python -m venv .venv
# Windows:        .venv\Scripts\activate
# macOS / Linux:  source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env        # Windows: copy .env.example .env
```

## Environment variables (`.env`)
| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(empty)* | Leave empty for **mock mode**. Set a key to enable real AI replies and extraction |
| `AI_MODEL` | `claude-sonnet-5-5` | Model name sent to the Anthropic Messages API |
| `AI_TIMEOUT_SECONDS` | `30` | Per-call timeout before falling back to mock mode |
| `HOST` | `127.0.0.1` | Server bind address |
| `PORT` | `8000` | Server port |
| `DB_PATH` | `data/workflowai.db` | SQLite file (relative to repo root) |

## Start
```bash
python run.py
```
- App: <http://127.0.0.1:8000>
- Interactive API docs (Swagger): <http://127.0.0.1:8000/docs>

On first start a demo business ("Bright Future Coaching Centre") and 7 FAQs are created.
Edit them in the **Business & FAQs** tab, which is how you adapt the assistant to any business.
To reset all data, stop the server and delete `data/workflowai.db`.

Alternative start: `uvicorn backend.main:app --reload`

## Run automated tests
```bash
pytest
```
Tests use a temporary database and mock mode, so they need no API key or internet.

## Sample test cases (try these in the **Enquiry Desk**)
| # | Customer message | Expected result |
|---|---|---|
| 1 | `Hi, my name is Ankit Sharma. I want admission in the JEE batch for my son. Please call me urgently on 9876543210.` | Lead: **Ankit Sharma**, `9876543210`, urgency **high**; reply covers admission; 1 reminder due in ~1 h |
| 2 | `What are your timings and fees for the Class 10 maths coaching?` | **No lead** (general question); reply gives hours/fees from the FAQs |
| 3 | `Hello, this is Neha Verma. I need a spoken English course for my daughter, starting this week. My email is neha.verma@example.com` | Lead with email contact, urgency **medium**; reminder due in ~24 h |
| 4 | `Do you offer a demo class? I am Rohit, number 98111 22334. No hurry, just checking for next month.` | Lead `9811122334`, urgency **low**; reminder due in ~72 h |
| 5 | `I want to join your NEET batch, please tell me about admission` | Lead without contact; reply **asks for phone/email**; extra "Collect contact details" reminder in ~2 h |
| 6 | Send test 1 again, or any message containing `9876543210` | **Same lead is updated** (no duplicate); urgency never downgrades |
| 7 | In **Leads**, set a lead to **won** | Its pending reminders are auto-dismissed; conversion rate on the dashboard rises |
| 8 | In **Reminders**, add a task due in the past | Appears highlighted as **overdue** and is counted on the dashboard |

## REST API quick reference
```bash
curl -X POST http://127.0.0.1:8000/api/enquiries -H "Content-Type: application/json" \
  -d '{"message":"I am Sita. I need a quote for 50 posters, call 9811122233 asap","channel":"whatsapp"}'

curl "http://127.0.0.1:8000/api/leads?status=new&urgency=high&q=sita"
curl -X PATCH http://127.0.0.1:8000/api/leads/1 -H "Content-Type: application/json" -d '{"status":"contacted"}'
curl "http://127.0.0.1:8000/api/reminders?status=overdue"
curl http://127.0.0.1:8000/api/dashboard
```
| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Status and AI mode |
| GET, PUT | `/api/business` | Business profile |
| GET, POST | `/api/faqs` · PUT, DELETE `/api/faqs/{id}` | Knowledge base |
| POST, GET | `/api/enquiries` | Process an enquiry / list history |
| GET, POST | `/api/leads` · GET, PATCH, DELETE `/api/leads/{id}` | Leads (filters: `status`, `urgency`, `q`) |
| GET, POST | `/api/reminders` · PATCH, DELETE `/api/reminders/{id}` | Reminders (`status`: pending/overdue/done/dismissed) |
| GET | `/api/dashboard` | Summary metrics |

## Project structure
```
backend/   config, SQLite schema, routes, schemas, services (ai, kb, extractor, workflow)
frontend/  index.html, css/styles.css, js/app.js (no build step)
tests/     pytest API and extraction tests
data/      SQLite database (git-ignored)
```

## Troubleshooting
- **Badge shows "Mock mode"**: `ANTHROPIC_API_KEY` is empty or `.env` was not created.
- **AI key set but replies look rule-based**: check the server log for `AI reply failed (...)`; the app fell back because of a network/auth error.
- **`ModuleNotFoundError: backend`**: run commands from the repository root (`workflowai/`).
- **Port in use**: change `PORT` in `.env`.

## Roadmap ideas
WhatsApp Business API webhook, email/SMS reminder delivery, multi-business (multi-tenant) accounts, authentication, CSV export.