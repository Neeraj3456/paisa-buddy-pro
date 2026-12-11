"""FastAPI backend: receipt extraction, expenses, budgets, streaming agent chat. Docs at /docs."""
import json
import re
from functools import lru_cache
from typing import Iterator, List, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from pipeline import config
from pipeline.schemas import BudgetIn, ChatRequest, ExpenseIn, ExpenseOut, Receipt
from pipeline.store import ExpenseStore, month_range
from pipeline.tools import budget_report
from pipeline.vision import ReceiptExtractionError, extract_receipt

app = FastAPI(title="Paisa Buddy Pro API", version="1.0.0",
              description="AI receipt & budget agent: vision extraction, expense storage, RAG-grounded chat.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}


# ---- dependencies (overridable in tests) ------------------------------
@lru_cache
def get_store() -> ExpenseStore:
    return ExpenseStore(config.DB_PATH)


@lru_cache
def get_agent():
    from pipeline.agent import PaisaAgent
    from pipeline.rag import KnowledgeBase
    return PaisaAgent(get_store(), KnowledgeBase())


def get_extractor():
    return extract_receipt


def current_user(x_user_id: str = Header("demo")) -> str:
    if not re.fullmatch(r"[\w\-]{1,40}", x_user_id):
        raise HTTPException(400, "X-User-Id must be 1-40 letters, digits, _ or -")
    return x_user_id


def valid_month(month: Optional[str] = Query(None, description="YYYY-MM")) -> Optional[str]:
    if month and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(422, "month must be YYYY-MM")
    return month


# ---- routes -----------------------------------------------------------
@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "llm_configured": bool(config.GOOGLE_API_KEY)}


@app.post("/receipts/extract", response_model=Receipt, tags=["receipts"])
async def extract(file: UploadFile = File(...), extractor=Depends(get_extractor)):
    """Vision-LLM extraction. Returns a draft for the user to confirm; nothing is saved."""
    if file.content_type not in ALLOWED_MIME:
        raise HTTPException(415, f"Unsupported file type. Use one of {sorted(ALLOWED_MIME)}")
    data = await file.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Image too large")
    try:
        return extractor(data, file.content_type)
    except ReceiptExtractionError as exc:
        raise HTTPException(422 if config.GOOGLE_API_KEY else 503, str(exc))


@app.post("/expenses", response_model=ExpenseOut, status_code=201, tags=["expenses"])
def add_expense(exp: ExpenseIn, user: str = Depends(current_user), store: ExpenseStore = Depends(get_store)):
    return ExpenseOut(id=store.add_expense(user, exp), **exp.model_dump())


@app.get("/expenses", response_model=List[ExpenseOut], tags=["expenses"])
def list_expenses(month: Optional[str] = Depends(valid_month), category: Optional[str] = None,
                  user: str = Depends(current_user), store: ExpenseStore = Depends(get_store)):
    start, end = month_range(month) if month else (None, None)
    return store.query(user, start, end, category)


@app.delete("/expenses/{expense_id}", status_code=204, tags=["expenses"])
def delete_expense(expense_id: int, user: str = Depends(current_user), store: ExpenseStore = Depends(get_store)):
    if not store.delete_expense(user, expense_id):
        raise HTTPException(404, "Expense not found")


@app.get("/summary", tags=["dashboard"])
def summary(month: Optional[str] = Depends(valid_month), user: str = Depends(current_user),
            store: ExpenseStore = Depends(get_store)):
    return {**store.summary(user, month), "budget_report": budget_report(store, user, month)}


@app.get("/budgets", tags=["budgets"])
def get_budgets(user: str = Depends(current_user), store: ExpenseStore = Depends(get_store)):
    return store.get_budgets(user)


@app.put("/budgets", tags=["budgets"])
def put_budget(b: BudgetIn, user: str = Depends(current_user), store: ExpenseStore = Depends(get_store)):
    store.set_budget(user, b.category, b.monthly_limit)
    return store.get_budgets(user)


def _sse(events: Iterator[dict]) -> Iterator[str]:
    try:
        for ev in events:
            yield f"data: {json.dumps(ev)}\n\n"
    except Exception as exc:  # noqa: BLE001
        yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"


@app.post("/chat/stream", tags=["chat"])
def chat_stream(req: ChatRequest, user: str = Depends(current_user), agent=Depends(get_agent)):
    """Server-sent events: token | tool | chart | error | done."""
    return StreamingResponse(_sse(agent.stream(user, req.session_id, req.message)), media_type="text/event-stream")


@app.post("/chat", tags=["chat"])
def chat(req: ChatRequest, user: str = Depends(current_user), agent=Depends(get_agent)):
    events = list(agent.stream(user, req.session_id, req.message))
    return {"reply": "".join(e["text"] for e in events if e["type"] == "token"),
            "tools": [e["name"] for e in events if e["type"] == "tool"],
            "charts": [e["url"] for e in events if e["type"] == "chart"]}


@app.get("/charts/{name}", tags=["chat"])
def chart(name: str, user: str = Depends(current_user)):
    path = config.CHART_DIR / re.sub(r"[^\w.\-]", "", name)
    if not name.startswith(f"{user}_") or not path.is_file():
        raise HTTPException(404, "Chart not found")
    return FileResponse(path, media_type="image/png")
