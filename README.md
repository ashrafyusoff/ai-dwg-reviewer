# Local AI Mechanical Drawing Reviewer

A local-first, AI-assisted mechanical engineering drawing review system designed for semiconductor manufacturing equipment engineers reviewing supplier PDF drawings.

> **Engineering Assistant Principle**: This software assists human mechanical engineers by extracting drawing specifications, retrieving internal standards, executing deterministic rule checks, and running AI-assisted design analysis. **It is not an independent approval authority** — all verification and final engineering approval decisions remain under human control.

---

## Architecture Overview

| Layer | Technology | Responsibility |
| :--- | :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS v4, shadcn/ui, Lucide React, Recharts | Enterprise UI, 5-step drawing review wizard, interactive split-screen PDF viewer with normalized highlight boxes, rule/library/agent management |
| **Backend** | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2.x | REST API, background review orchestration, PDF rendering & extraction, hybrid RAG, deterministic rule engine, AI provider adapters, PDF report generation |
| **Database** | SQLite (WAL mode, local file `application_data/reviewer.db`) | Structured storage for reviews, findings, immutable rule versions, documents, RAG chunks, lessons learned, settings, and audit logs |
| **PDF & OCR** | PyMuPDF, pdfplumber, OpenCV, RapidOCR (ONNX) | Vector text & coordinate extraction, automatic offline OCR fallback for scanned drawings, high-DPI rendering, overlapping sheet tiling for large A0–A2 sheets |
| **RAG / Retrieval** | `rank_bm25` + `scikit-learn` TF-IDF word/char n-grams + TruncatedSVD LSA | Local hybrid keyword + semantic search with explicit applicability metadata filtering (Product / Platform / Part Category) |
| **AI Providers** | Provider-independent `AIProvider` interface (`GeminiProvider`, `DeepSeekProvider`, `AzureProvider`) | Switch seamlessly between Google Gemini, DeepSeek, and Microsoft Azure AI without changing the review workflow |
| **Reporting** | ReportLab | 7-section engineering PDF review report saved automatically to `application_data/review_reports/` |
| **Credential Security** | Python `keyring` (Windows Credential Manager) + `.env` fallback | API keys never leave the Python backend and are never exposed in React or `localStorage` |

---

## Directory Structure

```text
c:\dev\design-review\
├── backend\
│   ├── app\
│   │   ├── main.py                  # FastAPI entry point, lifespan seeding, logging
│   │   ├── config.py                # Local data paths & bootstrap config
│   │   ├── database.py              # SQLite engine & session factory
│   │   ├── models.py                # SQLAlchemy ORM models
│   │   ├── routers\                 # dashboard, drawings, documents, rules, agents, reviews, settings
│   │   └── services\
│   │       ├── pdf_processing.py    # High-res rendering, vector extraction, RapidOCR, sheet tiling
│   │       ├── extraction.py        # Dimensions, tolerances, threads, GD&T, materials, title block
│   │       ├── units.py             # Deterministic unit conversion (mm, inch, µm, µin, deg)
│   │       ├── knowledge.py         # Document chunking & feature summarization
│   │       ├── retrieval.py         # Hybrid BM25 + semantic RAG retrieval
│   │       ├── rule_engine.py       # Deterministic rule engine (9 check types)
│   │       ├── review_engine.py     # Unified review orchestrator + benchmark evaluation
│   │       ├── report_generator.py  # 7-section engineering PDF report builder
│   │       ├── credentials.py       # Windows Credential Manager / env credential store
│   │       ├── seed.py              # Starter rules & fictional sample PDF generator
│   │       └── ai\                  # base, gemini, deepseek, azure, openai_compat, registry
│   ├── tests\                       # Comprehensive pytest suite
│   └── requirements.txt
├── frontend\
│   ├── src\
│   │   ├── App.tsx                  # Routing across all 8 modules
│   │   ├── components\              # Layout, PdfViewer (zoom/pan/highlights), StatusBadge, ui/
│   │   ├── lib\api.ts               # Typed API client
│   │   ├── types\api.ts             # TypeScript API models
│   │   └── pages\                   # Dashboard, NewReview, ReviewWorkspace, Standards, References, Rules, History, Agents, Settings
│   ├── package.json
│   └── vite.config.ts               # Proxies /api to http://127.0.0.1:8000
├── application_data\                # Created automatically at runtime (gitignored)
│   ├── drawings\
│   ├── standards\
│   ├── reference_drawings\
│   ├── review_reports\
│   ├── extracted_data\
│   ├── page_cache\
│   ├── logs\
│   └── reviewer.db
├── .env.example
├── .gitignore
├── start.ps1                        # One-click PowerShell launcher
└── start.bat                        # Double-click Windows launcher
```

---

## Installation & Setup (Windows)

### Prerequisites
- Python 3.12+ (installed via `uv` or standard Python installer)
- Node.js 20+ and npm

### 1. Backend Setup
```powershell
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```
*(Or with standard Python: `python -m venv .venv; .venv\Scripts\pip install -r requirements.txt`)*

### 2. Frontend Setup
```powershell
cd frontend
npm install
```

### 3. Starting the Application

**Option A — One-click launcher (recommended):**
Double-click `start.bat` or run:
```powershell
.\start.ps1
```

**Option B — Manual startup (two terminals):**
Terminal 1 (Backend):
```powershell
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Terminal 2 (Frontend):
```powershell
cd frontend
npm run dev
```
Open `http://127.0.0.1:5173` in your browser.

---

## Configuring the Three AI Agents

Navigate to **AI Agent Settings** (`/agents`) in the web interface (or copy `.env.example` to `.env` for development).

1. **Gemini Agent (Google)**
   - Obtain an API key from [Google AI Studio](https://aistudio.google.com/apikey).
   - Recommended models: `gemini-2.5-pro` (best accuracy) or `gemini-2.5-flash` (faster).
   - Natively multimodal: analyses high-resolution rendered drawing images and large-sheet tiles directly.
2. **DeepSeek Agent**
   - Obtain an API key from [DeepSeek Platform](https://platform.deepseek.com/api_keys).
   - Models: `deepseek-chat`, `deepseek-reasoner`.
   - Public DeepSeek chat models are text-only; the adapter automatically sends locally extracted vector/OCR text, dimensions, and RAG standards rather than unsupported image payloads.
3. **Azure AI Agent (Microsoft Azure AI Foundry / Azure OpenAI)**
   - Requires an actual deployed model endpoint in your Azure subscription (e.g., `https://<resource>.openai.azure.com`) and deployment name (e.g., `gpt-4o`).
   - Supports three API styles: *Azure OpenAI Deployment*, *Azure OpenAI v1*, and *AI Foundry Inference*.
   - **Note**: Microsoft 365 Copilot, Copilot Chat, and GitHub Copilot do not provide a general-purpose model API for this adapter.

### Cloud Data & Local Privacy Notice
- All supplier drawings, engineering standards, reference drawings, rules, findings, and SQLite tables stay **strictly local** on your Windows machine.
- When you execute a **Cloud AI** review, the necessary drawing text/rendered pages and selected standard excerpts are sent to the chosen AI provider.
- If a provider fails or is unreachable, the system reports the exact error and **never silently switches to another provider**.
- Two non-cloud execution modes are also built in:
  - **Offline Rules & Extraction Only**: local PDF/OCR extraction + RAG + reference comparison + deterministic rule checks with zero outbound network calls.
  - **Local Test Mode**: clearly labelled `[TEST MODE]` simulated AI mode for testing the workflow without API keys.

---

## Running Tests

```powershell
# Backend automated test suite (PDF/OCR, Rule Engine, 3 AI Providers, End-to-End + PDF Report)
cd backend
.venv\Scripts\python.exe -m pytest -v tests/

# Frontend TypeScript & Vite build verification
cd frontend
npm run build
```

---

## Single-User Review Container Lifecycle & Visual Reports

- **5-Review Container Limit:** Each single user maintains up to **5 active review containers** (configurable via `Max Review Containers / User` in Application Settings). When 5/5 slots are used, creating a 6th prompts the user to export a PDF report and permanently delete an older container, or link the drawing as a revision inside an existing container.
- **Linked Revisions:** Revised supplier PDFs (Rev B, Rev C, etc.) can be uploaded directly into an existing review container via **Upload New Revision** without consuming another slot. Previous revisions and their PDF reports remain archived in the container's **Revisions** tab.
- **Visual PDF Reports:** Every generated PDF report embeds **annotated drawing page snapshots** (highlighted bounding boxes with finding numbers) alongside the 7 structured engineering sections so exported reports remain self-contained permanent records even after deleting old review containers.

---

## Deployment Stages & Scalability

See [docs/DEPLOYMENT_STAGES.md](docs/DEPLOYMENT_STAGES.md) and the container definitions in `deploy/` (`Dockerfile.backend`, `Dockerfile.frontend`, `docker-compose.yml`, `nginx.conf`) for moving from:
- **Stage 1:** Local single-user Windows workstation (SQLite + local `application_data/`)
- **Stage 2:** Department server (PostgreSQL + Alembic migrations + shared NAS/Blob storage + corporate SSO)
- **Stage 3:** Company-wide deployment (Redis worker queue + `pgvector` RAG + multi-node scaling)
