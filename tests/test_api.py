from fastapi.testclient import TestClient

from api import main
from pipeline.schemas import Receipt
from pipeline.vision import ReceiptExtractionError


class FakeAgent:
    def stream(self, user, session, message):
        yield {"type": "tool", "name": "spending_summary", "args": {}}
        yield {"type": "token", "text": "Hello "}
        yield {"type": "token", "text": user}
        yield {"type": "done"}


def client(store, extractor=None):
    main.app.dependency_overrides[main.get_store] = lambda: store
    main.app.dependency_overrides[main.get_agent] = lambda: FakeAgent()
    main.app.dependency_overrides[main.get_extractor] = lambda: (extractor or (lambda b, m: Receipt(total=10)))
    return TestClient(main.app)


def test_health_and_openapi(store):
    c = client(store)
    assert c.get("/health").json()["status"] == "ok"
    assert "/chat/stream" in c.get("/openapi.json").json()["paths"]


def test_expense_crud_and_summary(store):
    c = client(store)
    h = {"X-User-Id": "neeraj"}
    r = c.post("/expenses", json={"merchant": "KFC", "total": 1500, "category": "food", "date": "2026-12-02"}, headers=h)
    assert r.status_code == 201 and r.json()["category"] == "Food"
    c.put("/budgets", json={"category": "Food", "monthly_limit": 1000}, headers=h)
    s = c.get("/summary?month=2026-12", headers=h).json()
    assert s["total"] == 1500 and s["budget_report"]["budgets"][0]["status"] == "OVER"
    assert c.get("/expenses?month=2026-12", headers={"X-User-Id": "someone"}).json() == []
    assert c.delete(f"/expenses/{r.json()['id']}", headers=h).status_code == 204
    assert c.delete("/expenses/999", headers=h).status_code == 404


def test_validation_errors(store):
    c = client(store)
    assert c.post("/expenses", json={"merchant": "x", "total": -1}).status_code == 422
    assert c.get("/summary?month=2026-13").status_code == 422
    assert c.get("/summary", headers={"X-User-Id": "bad id!"}).status_code == 400


def test_receipt_upload_rules(store):
    c = client(store)
    ok = c.post("/receipts/extract", files={"file": ("r.jpg", b"123", "image/jpeg")})
    assert ok.status_code == 200 and ok.json()["total"] == 10
    assert c.post("/receipts/extract", files={"file": ("r.txt", b"x", "text/plain")}).status_code == 415

    def boom(b, m):
        raise ReceiptExtractionError("unreadable")
    assert client(store, boom).post("/receipts/extract", files={"file": ("r.png", b"1", "image/png")}).status_code in (422, 503)


def test_chat_stream_sse(store):
    c = client(store)
    r = c.post("/chat/stream", json={"message": "hi"}, headers={"X-User-Id": "bob"})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.text.count("data: ") == 4
    j = c.post("/chat", json={"message": "hi"}, headers={"X-User-Id": "bob"}).json()
    assert j["reply"] == "Hello bob" and j["tools"] == ["spending_summary"]
    assert c.post("/chat", json={"message": ""}).status_code == 422
