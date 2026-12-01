# Technical Projects

This repository collects six separate technical projects. **Each project lives in its own branch**, and the `main` branch holds only this index. Every branch has its own `README.md` and `docs/` with the complete details.

```bash
git clone git@github.com:ankush-ksharma/Technical_Projects.git
cd Technical_Projects
git branch -a                 # list all project branches
git checkout <branch-name>    # switch to a project
```

## Contents

| # | Branch | Project | Domain | Tech stack |
|---|---|---|---|---|
| 1 | [`Kubernetes`](../../tree/Kubernetes) | API + database on Kubernetes (GKE) with FinOps | Cloud / DevOps | Python Flask, PostgreSQL 15, Docker, Kubernetes (StatefulSet, Deployment, Ingress, HPA, ConfigMap, Secret) |
| 2 | [`ai_Travel_Assistant`](../../tree/ai_Travel_Assistant) | AI travel planning assistant | GenAI: RAG + MCP | Streamlit, LangChain, Chroma, HuggingFace TEI (bge embeddings + reranker), FastMCP, OpenAI GPT-4o, Docker Compose |
| 3 | [`ai_churn_prediction`](../../tree/ai_churn_prediction) | Telco customer churn prediction | Machine learning | pandas, scikit-learn, Jupyter, FastAPI, joblib |
| 4 | [`ai_in_sdlc`](../../tree/ai_in_sdlc) | Invoice approval app for AI-in-SDLC demos | AI-assisted software engineering | .NET 8 Web API, vanilla JS UI, xUnit, Playwright |
| 5 | [`llm_hostel_concierge`](../../tree/llm_hostel_concierge) | Sunrise Hostel multi-agent concierge | Agentic AI | LangGraph, MCP (stdio), Streamlit, OpenAI, pytest |
| 6 | [`n8n`](../../tree/n8n) | ShopNow incident router | Low-code AI automation | n8n 2.49, AI Agent node, Google Sheets, OpenAI, Python code nodes, Docker Compose |

---

## 1. `Kubernetes`: API and database on Kubernetes

**Goal:** deploy a containerised, cloud-native two-tier application (API + database) on Kubernetes (GKE). It needs high availability, autoscaling, persistent storage and secure configuration, plus answers to the FinOps questions.

### Architecture

```
Internet ──► Ingress (app-ingress) ──► api-service (NodePort)
                                            │
                                 api-deployment (4–10 Flask pods, HPA)
                                            │
                                  db-service (ClusterIP)
                                            │
                       postgres-db StatefulSet (PostgreSQL 15, 1Gi PVC)
```

### Kubernetes resources

| Manifest | Resources | Purpose |
|---|---|---|
| `k8s/01-config.yaml` | ConfigMap `app-config`, Secret `db-secret` | DB host, name and user as config; password as a Base64 Secret |
| `k8s/02-database.yaml` | ConfigMap `db-init-script`, StatefulSet `postgres-db`, Service `db-service` | PostgreSQL 15 with a 1Gi `volumeClaimTemplate`. The init SQL is mounted at `/docker-entrypoint-initdb.d` and creates the `NAGAP_USER_INFO` table with 10 seed records |
| `k8s/03-api-service.yaml` | Deployment `api-deployment` (4 replicas, RollingUpdate), Service `api-service` | Flask API image `ankushshwork/api-service:v3`, readiness probes, CPU/memory requests and limits |
| `k8s/04-ingress-hpa.yaml` | Ingress `app-ingress`, HPA `api-hpa` | External routing; autoscaling from 4 to 10 pods at 50% average CPU |

### Application (`application/`)

- `app.py`: Flask app using `psycopg2` connection pooling. It reads DB settings from environment variables.
  - `GET /`: dashboard listing the candidate records
  - `GET/POST /add`: add a candidate
  - `GET /api/data`: JSON API
  - `GET /healthz`: health check for the probes
- `Dockerfile`, `requirements.txt`, `init/database_initialization.sql`
- `docker-compose.yml`: local run with `postgres:15-alpine`

### FinOps answers (in the branch README)

1. **Requests and limits** for the API tier: requests `64Mi`/`100m`, limits `128Mi`/`250m`.
2. **Three ways to cut costs:** right-sizing with VPA, the GKE Cluster Autoscaler, and Spot/Preemptible VMs for the stateless API tier.
3. **Metrics-driven tuning:** compare `kubectl top pods` usage against requests, then start low, monitor, adjust to p95, and repeat.

### Links

- Source repo: [ankush-ksharma/Kube_Assignment1](https://github.com/ankush-ksharma/Kube_Assignment1.git)
- Docker Hub: [ankushshwork/api-service](https://hub.docker.com/repository/docker/ankushshwork/api-service/general)

### Run

```bash
git checkout Kubernetes
docker-compose up                    # local: Flask + Postgres
kubectl apply -f k8s/                # cluster: apply manifests in order 01 → 04
kubectl get pods,svc,ingress,hpa
```

**Docs in branch:** `README.md` (approach and FinOps), `documentation.md` (requirements, assumptions, resource justification, step-by-step approach), `video-recording-commands.md`

---

## 2. `ai_Travel_Assistant`: AI travel planning assistant

**Goal:** a conversational trip planner. It combines **RAG** over a travel knowledge base with **live data from MCP tools** to give grounded, cited, weather-aware and budget-adjusted itineraries.

> Example: *"I have a budget of INR 60,000. Convert it to SGD and suggest a three-day itinerary to Singapore."*

### Architecture (Docker Compose, 5 services)

| Service | Image / tech | Port |
|---|---|---|
| `app` | Streamlit + LangChain agent (`src/app.py`) | 8501 |
| `chroma-db` | Chroma vector DB (cosine distance, collection `travel_assistant`) | 8000 |
| `embedding-server` | HuggingFace TEI running `BAAI/bge-base-en-v1.5` | 8081 |
| `reranker-server` | HuggingFace TEI running `BAAI/bge-reranker-base` (cross-encoder) | 8082 |
| `mcp-server` | FastMCP: `fetch_weather` (OpenWeatherMap), `fetch_currency_conversion` (Frankfurter) | 8080 |

### RAG pipeline

- **Ingest:** PDF → PyMuPDF extraction → clean → chunk (700 characters, 150 overlap) → detect the country per page (`pycountry`) → tag `doc_type` → embed → store in Chroma. This runs automatically on startup through `entrypoint.sh`.
- **Query:** detect the country → cosine search (k=10, filtered by country) → cross-encoder rerank → keep the top 3 above the score threshold → GPT-4o answer with citations.

### Key engineering decisions and fixes

- **Embedding model:** moved from `all-MiniLM-L6-v2` (256-token limit) to `nomic-embed-text-v1`, then settled on `bge-base-en-v1.5`.
- **Relevance score bug:** the Chroma collection was defaulting to L2 distance while LangChain assumed cosine. Fixed with `hnsw:space: cosine`.
- **Cross-encoder reranker:** added so that near-identical queries for different destinations (Singapore vs Tokyo) are told apart. The threshold was re-tuned from 0.5 to about 0.05, and the app falls back gracefully if the reranker fails.
- **Prompt engineering:** the system prompt has sections for Role, Tools, Workflow, Grounding & Citation, Memory, Output Format and Scope. Facts are tagged `(Source: …)` or `(Live: …)`, and the model's own ideas are tagged `(AI Suggestion)`.

### Features

Multi-turn chat with memory (budget, pace, interests), automatic tool selection, a sources panel, document upload and delete, a retrieval test box, and index reset. When data isn't available, the assistant says so instead of making it up.

### Development phases

1. Notebooks: `01_pdf_extraction_exp`, `02_vector_store_tst`, `03_check_mcps`
2. Dockerised backend with health-checked startup order
3. Streamlit frontend

**Knowledge base:** 7 Singapore travel PDFs (Wikivoyage, Visit Singapore itineraries, family trips, festivals, and more) in `src/data/`.

### Run

```bash
git checkout ai_Travel_Assistant
# .env → OPENAI_API_KEY=..., OPENWEATHER_API_KEY=...
docker compose up -d --build
# open http://localhost:8501
```

**Docs in branch:** `README.md` (architecture, prompt strategy, acceptance criteria, sample Q&A runs with tool traces)

---

## 3. `ai_churn_prediction`: Telco customer churn prediction

**Goal:** an end-to-end ML project that predicts whether a telecom customer will churn. It covers EDA, feature engineering, model selection, and serving the model as a REST API.

### Approach

1. **Data quality:** no missing values or duplicates. `TotalCharges` is converted to numeric, `customerID` is dropped, and `Churn` is mapped to 1/0.
2. **Split:** 70/30, stratified on `Churn`. The data is imbalanced, with about 26% churn.
3. **EDA** (on the training set only): the strongest churn drivers are month-to-month contracts (about 43% churn vs 3% on two-year contracts), electronic-check payment (about 46%), fiber-optic internet, no tech support or online security, low tenure, and high monthly charges.
4. **Statistical feature selection:** correlation heatmap, chi-square test, and VIF for multicollinearity. `Average_Monthly_Charges` was dropped as redundant.
5. **Engineered features:** `Service_Count`, `Support_Count`, `AutoPayment`, `FamilyCustomer`, `CustomerType` (New / Regular / Loyal).
6. **Preprocessing:** `ColumnTransformer` with `StandardScaler` for numeric columns and `OneHotEncoder` for categorical ones, fitted on the training data only.
7. **Model:** Decision Tree tuned with `GridSearchCV` (5-fold, scored on **F1** because of the class imbalance). It is saved with `joblib` and served by FastAPI.

### Bonus: comparison of 20 models (test set, sorted by F1)

| Model | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|
| **Random Forest** | 0.522 | 0.815 | **0.637** | 0.753 |
| SGD Classifier | 0.516 | 0.800 | 0.628 | 0.748 |
| Logistic Regression | 0.516 | 0.797 | 0.626 | 0.747 |
| Tuned Decision Tree (deployed) | 0.614 | 0.601 | 0.607 | 0.794 |
| Stacking Classifier | 0.678 | 0.522 | 0.590 | **0.807** |
| Decision Tree (unpruned) | 0.475 | 0.490 | 0.483 | 0.721 |

The comparison also covers Ridge, linear and RBF SVM, Extra Trees, Gradient, HistGradient and AdaBoost, KNN, Naive Bayes, LDA, QDA, an MLP, and a Voting classifier. Random Forest is best at catching churners. Stacking is best when false positives cost the most.

### API

```bash
git checkout ai_churn_prediction
pip install -r requirements.txt
python app.py                      # http://localhost:8000  (Swagger at /docs)
curl -X POST http://127.0.0.1:8000/predict \
     -H "Content-Type: application/json" -d @sample_request.json
# → {"prediction": "No", "churn_probability": 0.0108}
```

**Files:** `notebook/Exploratory_Data_Analysis.ipynb`, `notebook/Analysis.md` (full write-up), `data/TelcoCustomerChurn.csv` and its data dictionary, `model/churn_model.pkl`, `app.py`, `sample_request.json`

**Source repo:** [ankush-ksharma/churnPrediction_ML_EDA](https://github.com/ankush-ksharma/churnPrediction_ML_EDA)

---

## 4. `ai_in_sdlc`: Invoice approval demo app (AI in the SDLC)

**Goal:** a deliberately small, realistic codebase for live demos of AI across the software development lifecycle. The demos cover spec-driven development, agent conventions, AI code review, incident investigation, and CI pipeline analysis.

### The application

- **.NET 8 Web API** with a static HTML/JS UI (`wwwroot/`) and an in-memory repository. It runs with one command and needs no database.
- **Invoice lifecycle:** Draft → Pending Approval → Approved or Rejected. Rejecting requires a reason.
- **Session-based sign-in** with roles: `[RequireRole]`, where Approver or Admin can approve and only Admin can do destructive actions.
- **Domain rules** in `InvoiceApp.Domain`: `ApprovalService` and `DiscountCalculator` (quantity, loyalty and nonprofit discounts).
- **Tests:** xUnit (`ApprovalServiceTests`, `FakeInvoiceRepository`), plus a Playwright e2e scaffold.

| Demo user | Password | Role |
|---|---|---|
| `demo.approver` | `ChangeMe123!` | Approver |
| `demo.admin` | `ChangeMe123!` | Admin |

These are local demo accounts only, not real credentials.

### AI-in-SDLC material

| Folder / file | What it is for |
|---|---|
| `AGENTS.md`, `CLAUDE.md` | Project conventions for AI coding agents: layering, naming, test rules, and things never to do |
| `docs/use-cases/UC-1-bulk-approval.md` | Feature brief for the Spec Kit and BMAD demos: bulk approval with a summary, audit trail, and a second approver above $1,000 |
| `docs/use-cases/UC-2-partial-approval.md` | Feature brief for the OpenSpec demo: approve less than the invoiced amount, with a required note |
| `ops/evals/` | 10 fixed review diffs and a results template, to measure an AI reviewer's catch, miss and false-alarm rates |
| `ops/incidents/INC-2041/` | Evidence pack for "approvals slow and failing": alert, logs, metrics, deploy diff |
| `ops/incidents/INC-2047/` | Live-incident pack for "approved invoices not triggering notifications", investigated using read-only evidence |
| `ops/pipeline/` | Full CI pipeline YAML and timings for 20 runs, used for pipeline optimisation exercises |

### Run

```bash
git checkout ai_in_sdlc
dotnet run --project backend/src/InvoiceApp.Api     # http://localhost:5000
dotnet test backend/InvoiceApp.sln
cd e2e && npm install && npx playwright install chromium && npm test
```

---

## 5. `llm_hostel_concierge`: Sunrise Hostel multi-agent concierge

**Goal:** a guest-facing concierge built with **LangGraph**. An **orchestrator** talks to the guest and delegates to a **Booking** specialist and a **Kitchen** specialist. Their tools come from an **MCP server**. Safety rules are enforced in code, not in prompts.

### Architecture

```
Guest ─► Streamlit app (knows guest_id + room)
           └─► Orchestrator (chat history, no business tools)
                 ├─► ask_booking_specialist ─► Booking agent ─► MCP: get_my_booking, request_checkin*, request_checkout*
                 └─► ask_kitchen_specialist ─► Kitchen agent ─► MCP: get_menu, kitchen_status, place_order*
                                                                      └─► data/*.json
* = requires guest approval
```

### Safety built into the code

| Control | How it works |
|---|---|
| **Tool allow-lists** | Each specialist loads only its own tools (`BOOKING_TOOLS`, `KITCHEN_TOOLS`). Any other tool name is refused, and the orchestrator has no business tools at all |
| **Human approval** | Tools listed in `config/approval.yaml` trigger LangGraph `interrupt()`. The whole conversation pauses until the guest clicks Approve or Reject, then resumes with `Command(resume=…)` |
| **Context object** (extra credit) | `guest_id` and `room` are removed from the tool schemas and injected by code. The model can't ask for another room: in R6, "room 204" still returns room 305. The MCP server checks this again |
| **Limits** | `config/limits.yaml` caps model calls and tool runs per message for each agent, so loops are stopped cleanly |
| **Business rules** | The MCP tools check kitchen hours, stock, and booking status |

### Results

- **37 pytest tests**, run against the real MCP server with a scripted fake model, so no API key is needed. They cover allow-lists, approval, limits, context, and tools.
- **Reference prompts R1 to R7** were run with the real model. Traces are in `traces/reference/`, including checkout with approval (R2), room-service order with approval (R3), both specialists in one request (R5), the room-204 access attempt (R6), and an out-of-scope question (R7).
- Reading the traces turned up two real bugs, which were then fixed. They are documented in `docs/TESTING.md`.

### Run

```bash
git checkout llm_hostel_concierge
pip install -r requirements.txt
cp .env.example .env          # add OPENAI_API_KEY
streamlit run app.py          # chat UI
python run_reference.py       # R1–R7 → traces/reference/
pytest                        # 37 tests, no API key needed
```

**Docs in branch:** `docs/ARCHITECTURE.md`, `docs/SAFETY.md`, `docs/TESTING.md`, `docs/DESIGN_NOTE.md`, `docs/DEMO.md`

---

## 6. `n8n`: ShopNow incident router

**Goal:** an n8n workflow that tells a front-desk support agent **which team should handle a production incident and what to do first**. Every answer is guarded, checked against source data, and retried if wrong.

### Workflow

```
Manual Trigger → Incident Input → Redact Sensitive Text → Enrich Context
   → Load Team Directory + Incident History (Google Sheets) → Agent Input
   → Incident Routing Agent (OpenAI + team_directory & incident_history tools + structured output)
   → Check Agent Output ──pass──► Validate Decision → Final Summary
                         └─fail─► Retries left? ──yes──► back to agent with feedback
                                                └─no───► Needs Manual Routing
```

### What each guardrail does

| Step | Logic (`code/*.py`) |
|---|---|
| **Redaction** | Masks emails, card numbers, API keys and tokens, and phone numbers. Short numbers like "error 502" are kept |
| **Enrichment** | `severity_hint` comes from users affected (under 10 is low, 10 to 99 medium, 100 or more high), raised one level if money is involved. `urgency` comes from elapsed time (new, ongoing, prolonged) |
| **AI agent** | Uses the two Google Sheets tools to pick the team, contact, channel, a similar past incident, and the first action |
| **Output checks** | The answer must be valid JSON. The team name and contact details must match the team directory exactly. The matched incident ID must exist in the incident history. A high-severity incident can't get "just monitor" as its first action. Up to 2 retries, with the failure reason fed back to the agent |
| **Validation** | Checks the action against severity and the tone against urgency |
| **Final summary** | Plain text for the front desk, or a manual-routing message after 3 failed attempts |

### Tested scenarios

| Scenario | Result |
|---|---|
| Checkout failure (real Google Sheet) | Payments backend, INC-101, passed on attempt 1 |
| Search shows nothing | Catalog and search, INC-094, low / new |
| Wishlist broken | "No similar past incident found", nothing invented |
| Prompt forces a wrong team | Failed attempt 1, fixed on attempt 2 |
| Renamed team sheet | 3 failed attempts, then Needs Manual Routing |

### Run

```bash
git checkout n8n
cp .env.example .env          # OPENAI_API_KEY, OPENAI_MODEL, SHEET_URL, GOOGLE_SERVICE_ACCOUNT_FILE
./setup.sh                    # builds the workflow, starts n8n + runners, creates credentials, imports the workflow
# open http://localhost:5678
docker-compose up -d / docker-compose stop
```

Setup needs a Google Sheet created from `sheets/*.csv` and a Google service account key. Both steps are covered in `docs/SETUP.md`.

**Docs in branch:** `docs/WORKFLOW.md`, `docs/SETUP.md`, `docs/DEMO.md`. The workflow export is `workflow/incident_router.json`.
