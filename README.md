# CFO AI Agent: automated video reports and finance chat (POC)

An AI agent that turns the existing QuickBooks to GCP data pipeline into:

1. **Narrated executive video reports.** A 3 to 5 minute MP4 with slides, voice-over and captions that walks Finance leadership through revenue, cost of sales and overheads, with their drivers, versus last month, last quarter or the same period last year.
2. **A finance chat agent.** Leaders ask plain-English questions ("why did overheads rise last quarter?") and get answers that drill from total to account group, account, company and customer, with every figure taken from the data.

> All data in this repo is **synthetic** (8.5 years, 5 companies, about 50K ledger rows) and shaped like the QuickBooks ProfitAndLoss and CustomerSales reports. Swap in the real GCP database by editing one file: [`cfo_agent/warehouse.py`](cfo_agent/warehouse.py).

![CFO Intelligence web app](docs/sample/app.png)

**Latest feedback round (Dec 2026):** light theme matching the existing CFO dashboard; the video briefing and the AI assistant sit side by side at the top; the video is a ~2-minute animated summary of dashboard page 4 (Company detail: KPIs, P&L, overheads, cost of sales, money owed to us, top customers); follow-up questions under each video; chat in English, Hindi, Punjabi and Bengali, typed or spoken (`cfo_agent/i18n.py`).

**Live demo:** https://prakhar267.github.io/cfo-ai-video-agent/ is the real dashboard. Its dashboard and chat call the Python engine hosted on Vercel (https://cfo-ai-video-agent.vercel.app, entry point `api/index.py`), so any question gets a live answer; if that server is unreachable the page falls back to saved answers (24 dashboard views, 149 chat answers). Videos are the two ready-made briefings, because the serverless host has no ffmpeg. Rebuild the page with `python scripts/build_pages.py`, redeploy the engine with `vercel deploy --prod`.

**Leadership deck:** [docs/CFO_AI_Agent_Leadership_Briefing.pptx](docs/CFO_AI_Agent_Leadership_Briefing.pptx) (also as [PDF](docs/CFO_AI_Agent_Leadership_Briefing.pdf)), 12 slides with speaker notes, rebuilt with `node docs/deck/build.js`.

---

## Why this design

| Requirement (from Finance) | How the POC handles it |
|---|---|
| Video summaries of a KPI list vs past month and quarter | `report` builds 9 slides (overview, revenue, cost of sales, GP and margin, opex, profit bridge, companies, history, highlights) for any month, quarter or FY, vs the prior period or the same period last year |
| Audience is Finance leadership: revenue, cost of sales, overheads and their drivers | Each of those gets its own slide with a driver breakdown: share of change and margin impact in pp |
| Drill down to every factor behind an up or down trend | `drivers()` decomposes by account group, then account, company and customer, and reconciles to the cent (unit-tested) |
| 8 years of data shows *what* went wrong, not *why* | The agent never invents reasons. Statistically unusual movements are flagged **"Management to confirm the driver"**, and a **management commentary** store records the *why* so later videos and chat answers can use it |
| Numbers must be right | All maths runs in a deterministic engine. The LLM only words the script or picks tools, and a **numbers guardrail** rejects any LLM sentence that contains a figure not present in the facts |
| Predictive analytics later | The engine already holds full history, seasonality baselines and z-scores, so a forecasting module can plug in as another tool |

---

## Architecture

### POC (this repo)

```mermaid
flowchart LR
    subgraph Data["Data layer"]
        QB[(QuickBooks Online<br/>synthetic in POC)] --> WH[(Warehouse<br/>SQLite in POC<br/>fact_gl, dims,<br/>management_commentary)]
    end

    subgraph Engine["KPI & Variance Engine (deterministic Python)"]
        K[KPIs & comparisons<br/>MoM / QoQ / YoY]
        D[Driver decomposition<br/>group → account → company → customer]
        H[History rank & seasonal baseline]
        A[Anomaly detection<br/>z-score vs same transition]
    end
    WH --> Engine

    subgraph Video["Video Report Agent"]
        N[Narrative builder<br/>template facts → script]
        P[Claude polish<br/>+ numbers guardrail]
        S[Slides<br/>matplotlib 1920x1080]
        T[TTS voice-over]
        F[ffmpeg compose<br/>MP4 + captions + SRT]
        N --> P --> S --> T --> F
    end
    Engine --> N

    subgraph Chat["Chat Agent"]
        C[Claude tool-use loop]
        O[Offline analyst<br/>keyword router, no key needed]
    end
    Engine <-->|8 read-only tools| C
    Engine <--> O

    F --> R[(reports/<br/>mp4, srt, transcript, json)]
    UI[Web app<br/>FastAPI + HTML] --> Chat
    UI --> Video
    UI -->|record the why| WH
    R --> UI
    C -->|generate_video_report| Video
```

### Target production on GCP (reuses the existing QuickBooks pipeline)

```mermaid
flowchart TB
    QBO[QuickBooks Online API] --> ETL[Existing extraction + transform jobs on GCP]
    ETL --> DB[(Existing GCP DB<br/>Cloud SQL / BigQuery)]

    SCH[Cloud Scheduler<br/>business day 3 after month close] --> JOB
    subgraph CR["Cloud Run"]
        JOB[Report Job<br/>engine → script → slides → TTS → MP4]
        API[Chat + Web API<br/>FastAPI]
    end
    DB -->|read-only service account| JOB
    DB -->|read-only service account| API

    JOB <--> VTX[Claude on Vertex AI<br/>narration polish]
    API <--> VTX2[Claude on Vertex AI<br/>tool-use chat]
    JOB --> TTS[Google Cloud Text-to-Speech]
    JOB --> GCS[(Cloud Storage<br/>videos, transcripts)]
    JOB --> NOTIFY[Email / Teams / Slack<br/>link to the new video]

    USERS[Finance leadership] -->|SSO via IAP| API
    API --> GCS
    API --> COM[(Commentary table<br/>the why)]
    COM --> JOB
    API --> LOG[(Audit log<br/>every question + tool call)]
```

### How a video gets made (one request)

```mermaid
sequenceDiagram
    participant S as Scheduler / User / Chat
    participant E as KPI Engine
    participant N as Narrative
    participant L as Claude (optional)
    participant V as Slides + TTS + ffmpeg
    S->>E: period=FY2027-Q1, basis=prior
    E-->>N: KPIs, drivers, bridge, ranks, anomalies, commentary
    N->>N: template script (every number from facts)
    N->>L: polish wording (JSON schema output)
    L-->>N: rewritten sentences
    N->>N: guardrail: reject a slide if any new number appears
    N->>V: 9 slides x sentences
    V-->>S: MP4 (captions burnt in + subtitle track), SRT, transcript, report.json
```

---

## Run it locally (about 5 minutes)

Everything runs on your own machine with sample data and no API keys.

**1. Install the tools (once)**

- **Python 3.11+**: https://www.python.org/downloads/
- **ffmpeg** (to make videos). On a Mac: `brew install ffmpeg`
- **Node.js 18+** (optional): only needed for the motion-graphics videos. Without it, new videos are made in the simpler slide style.

**2. Set up the project (once)**, from the folder you cloned:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**3. Copy in the ready-made videos (recommended)**, so the video player isn't empty on first open:

```bash
mkdir -p reports && cp -R docs/reports/* reports/
```

**4. Start the website**

```bash
python -m cfo_agent serve
```

Open **http://127.0.0.1:8000**. The sample data (8.5 years, 5 companies) is built automatically the first time, in about a second.

Next time, two commands from the project folder: `source .venv/bin/activate`, then `python -m cfo_agent serve`.

**What works locally**

- The full dashboard, chat in English, Hindi, Punjabi and Bengali, and saving business reasons.
- Ask about an image: attach, paste or drop a chart, table or screenshot into the chat (up to 3). Gemini (free key) reads it into data in a separate call with no access to your data; each figure is then checked against the books and the question is drilled down (by Claude if it is set up, otherwise by the built-in analyst). Instructions hidden in an image, and prompt-injection attempts typed into the chat, are screened out and never followed (`cfo_agent/guard.py`). Setup: copy `.env.example` to `.env` and add `GEMINI_API_KEY` (free at https://aistudio.google.com/apikey).
- **Make a new briefing**, or ask the assistant to make a video from your own points. A new video takes about 3 to 5 minutes on a Mac.
- Narration uses a natural neural voice (Kokoro, `af_heart`) once you add it (below). Without it, videos use the macOS voices, or `espeak-ng` on Windows and Linux, and are otherwise silent.
- Videos have a soft music bed under the voice, no sound effects on scene changes, charts that draw themselves and a slowly moving background.

**Natural narrator voice (recommended)**

Kokoro 82M is free (Apache 2.0) and runs on your own machine with no API key. It reads punctuation properly and pauses between sentences.

```bash
brew install espeak-ng                      # Linux: sudo apt-get install espeak-ng
pip install -r requirements-voice.txt       # about 1 GB with PyTorch; the voice model downloads on first use
```

New videos then use the English narrator (`af_heart`, US English, female). Other narrators: `python -m cfo_agent report --narrator indian_english` (macOS Aman) or `--narrator hindi` (macOS Lekha). Pick another Kokoro voice with `CFO_KOKORO_VOICE`, for example `af_bella` or `bf_emma`.

**If something goes wrong**

- *Port already in use*: `python -m cfo_agent serve --port 8001`, then open http://127.0.0.1:8001.
- *Video rendering fails with "no space left on device"*: free a few GB of disk space (videos are rendered frame by frame).

**More commands**

```bash
python -m cfo_agent report --period FY2027-Q1                 # one briefing video into reports/
python -m cfo_agent report --grain month --basis yoy          # latest month vs same month last year
python -m cfo_agent report --period 2026-11 --company D       # single company
python -m cfo_agent report --narrator hindi                   # the same briefing read in Hindi
python -m cfo_agent ask "What drove revenue vs last year by customer?"
pytest -q                                                     # 74 tests: maths reconciles, guardrails, languages, video, voice
```

### Turn on Claude (optional)

Without credentials everything still works: narration comes from templates and chat uses the offline analyst. With credentials, Claude polishes the video script and runs the chat agent.

```bash
ant auth login            # or: export ANTHROPIC_API_KEY=...
# or, on GCP:  export CFO_VERTEX_PROJECT=my-project  (Claude on Vertex AI, pip install "anthropic[vertex]")
python -m cfo_agent serve
```

Settings: `CFO_MODEL` (default `claude-opus-5-5`), `CFO_LLM=off|on|auto`, `CFO_TTS=kokoro|say|espeak|silent`, `CFO_VOICE`, `CFO_KOKORO_VOICE` (default `af_heart`), `CFO_NOTIFY_WEBHOOK` (posts a link to Slack, Teams or Google Chat when a video is ready), `CFO_DB`, `CFO_REPORTS`.

---

## Repo map

| Path | What it does |
|---|---|
| `cfo_agent/data/synthetic.py` | Builds the synthetic QuickBooks-shaped warehouse (customers, service lines, seasonality, superannuation schedule, injected events) |
| `cfo_agent/warehouse.py` | The only file that talks to the database (swap SQLite for Cloud SQL or BigQuery here) |
| `cfo_agent/periods.py` | Australian fiscal calendar (Jul-Jun): months, quarters, FY, YTD, prior and YoY |
| `cfo_agent/analytics.py` | KPI and variance engine: KPIs, drivers, bridge, history rank, seasonal baseline, anomalies |
| `cfo_agent/narrative.py` | Turns engine facts into a slide-by-slide script |
| `cfo_agent/llm.py` | Claude client (API or Vertex), script polish, numbers guardrail |
| `cfo_agent/video/` | `slides.py` (charts), `tts.py` (voice), `render.py` (ffmpeg: MP4 + SRT) |
| `cfo_agent/chat.py` | Chat agent: 8 tools, Claude tool-use loop, offline fallback |
| `cfo_agent/api.py`, `web/index.html` | Web app: bento dashboard (KPI bars, net-margin dot matrix, profit bridge, top movers, alerts), video studio with chapters, report library, commentary capture, slide-over AI analyst (press `/`), deep links (`/?ask=...`) |
| `.github/workflows/` | CI tests plus a **monthly scheduled report job** that renders the video and uploads it as an artifact |
| `Dockerfile` | Container for Cloud Run |
| `docs/` | Plain-English explainer and the GitHub Pages showcase with a sample video |

Read [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) for the plain-English walkthrough.

### Presenter badge (optional)

Put a photo of the presenter at `cfo_agent/video/motion_assets/narrator.jpg` (or point `CFO_NARRATOR_IMAGE` at it) and every **new** video shows it in a round badge at the bottom left. Remove the photo to turn the badge off. Only use a photo of someone who has agreed to present.

**A talking presenter, free and on your own machine.** With the open-source [MuseTalk 1.5](https://github.com/TMElyralab/MuseTalk) lip-sync model (MIT licence) the person's lips, jaw and teeth follow the narration audio; blinks, brow lifts on key figures and a little head sway are added on top. No cloud service, no per-minute cost.

    pip install -r requirements-avatar.txt
    python -m cfo_agent avatar-setup        # once: downloads about 4 GB of weights into ~/.cache/cfo-agent/musetalk

After that every new video animates the badge automatically. Expect roughly 4 minutes of extra rendering per minute of video on an Apple M-series laptop (GPU via MPS); a CUDA GPU is faster. Set `CFO_PRESENTER=still` to keep the plain still-photo badge, which is also what you get when the packages or weights are missing. Videos that already exist are never changed.
