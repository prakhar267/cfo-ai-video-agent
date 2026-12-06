# How it works, in plain English

## The one-paragraph version

The existing pipeline already gets QuickBooks data into a GCP database and onto a dashboard. This project adds an **AI analyst on top of that database**. Once a month, without anyone asking, it works out what changed (revenue, cost of sales, overheads), finds *which* accounts, companies and customers caused the change, writes a script, and turns it into a **narrated video** for Finance leadership. Between videos, leaders can **chat** with the same analyst ("why did overheads go up?") and get answers with real figures. The AI never makes up numbers: a calculator does the maths and the AI only handles the words.

---

## The 5 building blocks

Think of it as a small finance team:

| Block | Plays the role of | What it does |
|---|---|---|
| **1. Warehouse** (`warehouse.py`) | The filing cabinet | Holds 8 years of monthly ledger rows: company, account, customer, amount. In the POC this is a local SQLite file; in production it's the existing GCP database. |
| **2. KPI and Variance Engine** (`analytics.py`) | The analyst with a calculator | Calculates KPIs and compares periods. It breaks every movement down to its parts and checks how unusual each one is against 8 years of history. This is plain Python maths with no AI, so the same input always gives the same answer. |
| **3. Narrative writer** (`narrative.py` + `llm.py`) | The report writer | Turns the engine's facts into a slide-by-slide script. Optionally Claude rewrites it to read more naturally, and a **guardrail** rejects any sentence that contains a number the engine didn't produce. |
| **4. Video studio** (`video/`) | The presentation team | Draws 9 slides with charts, records a voice-over for each sentence, adds captions, and joins everything into an MP4 with ffmpeg. |
| **5. Chat agent** (`chat.py`) | The analyst you can ask questions | Claude gets 8 "tools" (get KPIs, get drivers, trend, rank in history, find anomalies, read commentary, make a video). It picks the tools, reads the results and writes the answer. Without an API key, a simpler keyword-based analyst answers from the same tools. |

---

## What "drill down to every factor" means here

Take *Operating Expenses rose +$200.5K (+18.5%) last quarter*. The engine answers in layers:

1. **Which bucket?** Employee Costs +$131.5K, which is 65.6% of the increase and cost 1.7 pp of net margin
2. **Which account inside it?** Wages and salaries +$116.7K, Superannuation +$13.4K
3. **Which company?** Company A +$73.9K of the Employee Costs rise, then Company B +$21.7K
4. **Which customer?** (revenue only) New, lost and growing clients, for example *Redback Family Trust (D): -$71.5K, lost*

Every layer adds up exactly to the layer above. The tests check this to the cent.

## The "what vs why" gap, and how the POC handles it

The ledger records **what** happened, never **why** (a board-approved campaign, five new hires, a lost tender). So the agent:

1. **Never guesses the why.** It says "management to confirm the driver".
2. **Flags only what's worth asking about.** A movement is "unusual" if it's far from what normally happens in the same season. It uses a z-score against the same transition in prior years, for example Q4→Q1 in each of the last 7 years, and must also be material: at least 0.4% of revenue. That stops the video from flagging November software renewals, which happen every year, while it does flag a marketing spike of +58% against a usual +8%.
3. **Learns the why over time.** Anyone in Finance can type a one-line explanation in the web app ("Marketing: brand campaign approved in July"). From then on, the video and chat quote that explanation instead of asking again.

Over a few months this builds the business-context history that doesn't exist today. That history is also exactly what predictive analytics will need later.

## Why the numbers can be trusted

* **Single source of maths.** Videos, chat and charts all call the same engine functions.
* **The LLM never calculates.** In chat, Claude can only quote tool results; the system prompt forbids estimating. In videos, Claude only rewords sentences.
* **Numbers guardrail.** After Claude rewrites a slide, every figure in the new text (e.g. `$3.98M`, `+8.2%`, `-1.7 pp`) must exist in the original facts. If one doesn't, that slide keeps the template wording. The "How it was built" tab in the web app shows what happened for each slide.
* **Tests.** Group totals equal the sum of companies, drivers reconcile to totals, the profit bridge closes, and planted business events are detected.

## The monthly automation

`.github/workflows/monthly-report.yml` runs on the 3rd of each month. It renders the monthly video (vs last month) and the quarterly video (vs last quarter), then publishes them. In production the same command runs as a **Cloud Run Job** started by **Cloud Scheduler**: it uploads to Cloud Storage and posts a link to email, Teams or Slack through `CFO_NOTIFY_WEBHOOK`.

## Going from POC to production: the checklist

1. **Data:** point `warehouse.py` at the real Cloud SQL or BigQuery tables. Map QuickBooks account names to the driver groups (Employee Costs, Contractor Costs and so on) in `dim_account`. Use a read-only service account.
2. **Model:** set `CFO_VERTEX_PROJECT` to use Claude on Vertex AI, so data stays inside the GCP project and billing.
3. **Voice:** add a Google Cloud Text-to-Speech provider in `video/tts.py` for a natural voice. The POC uses the free system voice.
4. **Access:** put the web app behind Identity-Aware Proxy (company SSO). Log every question and tool call for audit.
5. **Delivery:** Cloud Scheduler, then a Cloud Run Job, then Cloud Storage, then email, Teams or Slack.
6. **Next use case:** add a `forecast` tool to the engine (seasonal baseline + trend, later ML). The chat agent and video can use it straight away.

## Glossary

* **MoM / QoQ / YoY:** month-on-month, quarter-on-quarter, year-on-year (same period last year).
* **pp (percentage points):** the difference between two percentages. A margin going from 19.5% to 17.2% is -2.3 pp.
* **Share of change:** how much of the total movement one driver explains. Shares can exceed 100% when other drivers move the opposite way.
* **Margin impact:** how many pp a cost line added to or removed from margin, after adjusting for revenue growth.
* **EBITDA (illustrative):** Gross profit minus operating expenses, before depreciation, interest and tax. It's labelled illustrative because QuickBooks doesn't define it.
* **Accrual basis:** revenue and costs are counted when earned or incurred, not when cash moves.
