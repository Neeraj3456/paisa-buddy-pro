"""SQLite persistence for expenses and budgets."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pipeline.schemas import ExpenseIn

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    merchant TEXT NOT NULL,
    date TEXT NOT NULL,
    items TEXT NOT NULL DEFAULT '[]',
    total REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'PKR',
    category TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_exp_user_date ON expenses(user_id, date);
CREATE TABLE IF NOT EXISTS budgets (
    user_id TEXT NOT NULL,
    category TEXT NOT NULL,
    monthly_limit REAL NOT NULL,
    PRIMARY KEY (user_id, category)
);
"""


def month_range(month: Optional[str] = None) -> Tuple[str, str]:
    """'YYYY-MM' (default: current month) -> (first_day, last_day) ISO strings."""
    if month:
        year, mon = (int(p) for p in month.split("-"))
    else:
        today = date.today()
        year, mon = today.year, today.month
    first = date(year, mon, 1)
    nxt = date(year + (mon == 12), (mon % 12) + 1, 1)
    return first.isoformat(), (nxt - timedelta(days=1)).isoformat()


class ExpenseStore:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _row(r) -> Dict:
        d = dict(r)
        d["items"] = json.loads(d.get("items") or "[]")
        d.pop("created_at", None)
        d.pop("user_id", None)
        return d

    # ---- expenses -------------------------------------------------
    def add_expense(self, user_id: str, exp: ExpenseIn) -> int:
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO expenses (user_id, merchant, date, items, total, currency, category, note) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (user_id, exp.merchant, exp.date, json.dumps([i.model_dump() for i in exp.items]),
                 exp.total, exp.currency, exp.category, exp.note),
            )
            return cur.lastrowid

    def query(self, user_id: str, start: Optional[str] = None, end: Optional[str] = None,
              category: Optional[str] = None, merchant: Optional[str] = None, limit: int = 200) -> List[Dict]:
        sql, args = "SELECT * FROM expenses WHERE user_id=?", [user_id]
        if start:
            sql += " AND date>=?"; args.append(start)
        if end:
            sql += " AND date<=?"; args.append(end)
        if category:
            sql += " AND lower(category)=lower(?)"; args.append(category)
        if merchant:
            sql += " AND lower(merchant) LIKE lower(?)"; args.append(f"%{merchant}%")
        sql += " ORDER BY date DESC, id DESC LIMIT ?"; args.append(limit)
        with self._conn() as c:
            return [self._row(r) for r in c.execute(sql, args).fetchall()]

    def delete_expense(self, user_id: str, expense_id: int) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (expense_id, user_id)).rowcount > 0

    def summary(self, user_id: str, month: Optional[str] = None) -> Dict:
        start, end = month_range(month)
        with self._conn() as c:
            by_cat = {r["category"]: round(r["s"], 2) for r in c.execute(
                "SELECT category, SUM(total) s FROM expenses WHERE user_id=? AND date BETWEEN ? AND ? "
                "GROUP BY category ORDER BY s DESC", (user_id, start, end))}
            daily = {r["date"]: round(r["s"], 2) for r in c.execute(
                "SELECT date, SUM(total) s FROM expenses WHERE user_id=? AND date BETWEEN ? AND ? "
                "GROUP BY date ORDER BY date", (user_id, start, end))}
            count = c.execute("SELECT COUNT(*) n FROM expenses WHERE user_id=? AND date BETWEEN ? AND ?",
                              (user_id, start, end)).fetchone()["n"]
        return {"month": start[:7], "total": round(sum(by_cat.values()), 2), "count": count,
                "by_category": by_cat, "daily": daily}

    # ---- budgets --------------------------------------------------
    def set_budget(self, user_id: str, category: str, limit: float) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO budgets (user_id, category, monthly_limit) VALUES (?,?,?) "
                      "ON CONFLICT(user_id, category) DO UPDATE SET monthly_limit=excluded.monthly_limit",
                      (user_id, category, limit))

    def get_budgets(self, user_id: str) -> Dict[str, float]:
        with self._conn() as c:
            return {r["category"]: r["monthly_limit"] for r in
                    c.execute("SELECT category, monthly_limit FROM budgets WHERE user_id=?", (user_id,))}
