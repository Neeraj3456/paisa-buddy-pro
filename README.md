---
title: Paisa Buddy Pro
emoji: 💰
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# 💰 Paisa Buddy Pro — AI Receipt & Budget Agent

Upload a receipt photo (or a JazzCash/Easypaisa screenshot) → a vision LLM extracts the data → you confirm → a tool-using agent answers budget questions in **English or Roman Urdu**, with exact numbers, charts and RAG-grounded advice.

GenAI Bootcamp capstone · Neeraj Kumar · SZABIST Karachi

**Live demo:** `<add your Hugging Face Space URL>` · **Walkthrough video:** `<add link>`

## Features
| Capability | How |
|---|---|
| Multimodal | Receipt image → Gemini vision → Pydantic-validated JSON |
| Agentic | LangChain tool-calling loop, 9 tools, per-session memory |
| RAG | Finance knowledge base (50/30/20, committees, student budgeting…) in ChromaDB |
| Streaming | Token-by-token SSE from FastAPI to Streamlit |
| Dashboard | Monthly totals, category/daily charts, budget alerts |
| Extra tools (bonus) | `calculator`, `generate_chart`, `web_search` |

Agent tools: `save_expense`, `query_expenses`, `spending_summary`, `calculator`, `set_budget`, `budget_advisor`, `generate_chart`, `knowledge_search`, `web_search`.

## Architecture
```mermaid
flowchart LR
    U[User] --> UI[Streamlit UI<br/>Chat · Upload · Dashboard]
    UI -- REST + SSE --> API[FastAPI<br/>/docs OpenAPI]
    API --> V[Vision LLM<br/>Gemini → Receipt JSON]
    API --> A[LangChain Agent<br/>tool-calling loop]
    A --> T{Tools}
    T --> DB[(SQLite<br/>expenses · budgets)]
    T --> KB[(ChromaDB<br/>finance RAG)]
    T --> C[Charts · Calculator · Web search]
    A --> L[Gemini LLM]
```

## Repository structure
```
data_prep/     knowledge-base markdown + build_kb.py
pipeline/      config, schemas, store, vision, rag, tools, agent
api/           FastAPI app (api/main.py)
ui/            Streamlit app (ui/app.py)
deployment/    start.sh, docker-compose.yml
tests/         pytest suite (core, API, agent loop)
Dockerfile     single-container build (HF Spaces / Render / Cloud Run)
.github/       CI (pytest) + auto-deploy to HF Space
```

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # put your GOOGLE_API_KEY (free at aistudio.google.com)
export $(grep -v '^#' .env | xargs)

uvicorn api.main:app --port 8000 &        # API docs: http://localhost:8000/docs
streamlit run ui/app.py                   # UI:       http://localhost:8501
pytest -q                                 # tests run offline, no API key needed
```
Docker: `docker compose -f deployment/docker-compose.yml up --build` → http://localhost:7860

## Deploy to Hugging Face Spaces (Docker)
1. Create a new Space → SDK **Docker** → name e.g. `paisa-buddy-pro`.
2. Space **Settings → Variables and secrets**: add secret `GOOGLE_API_KEY`.
3. Push this repo to the Space: `git remote add space https://huggingface.co/spaces/<user>/paisa-buddy-pro && git push space main`.
4. (Bonus CI/CD) In GitHub: add secret `HF_TOKEN` (write token) and variable `HF_SPACE=<user>/paisa-buddy-pro`; every merge to `main` tests then redeploys.
5. (Bonus observability) add `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` as Space secrets — LangChain traces agent runs automatically.

> **Note:** free Spaces have ephemeral disk, so SQLite data resets on restart. For persistence, attach Space persistent storage and set `DATA_DIR=/data`, or swap SQLite for a free Postgres (Neon/Supabase).

## API (OpenAPI at `/docs`)
`POST /receipts/extract` · `POST/GET /expenses` · `DELETE /expenses/{id}` · `GET /summary` · `GET/PUT /budgets` · `POST /chat/stream` (SSE) · `POST /chat` · `GET /health`.
Users are separated by the `X-User-Id` header (demo-level identity, no passwords).

## Rubric mapping
| Area | Where |
|---|---|
| Proposal | `docs/Paisa_Buddy_Pro___Capstone_Proposal.docx` |
| Data/embeddings | `data_prep/knowledge/`, `pipeline/rag.py` |
| Agent pipeline | `pipeline/agent.py`, `pipeline/tools.py`, `pipeline/vision.py` |
| API + Docker | `api/main.py`, `Dockerfile`, upload limits, validation, per-user isolation |
| UI/UX | `ui/app.py` (confirm-before-save, camera input, streaming chat) |
| Deployment | HF Spaces + `.github/workflows/ci.yml` |
| Docs/quality | this README, `tests/` (20 tests), type-validated schemas |
