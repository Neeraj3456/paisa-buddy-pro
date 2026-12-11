"""Agent tools. `make_tools` binds them to one user so the LLM can never touch other users' data."""
import ast
import json
import operator
import uuid
from pathlib import Path
from typing import List, Optional

from langchain_core.tools import tool

from pipeline import config
from pipeline.schemas import BudgetIn, ExpenseIn, normalize_date
from pipeline.store import ExpenseStore, month_range

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def safe_eval(expression: str) -> float:
    """Evaluate plain arithmetic only (no names, calls or attributes)."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")
    return ev(ast.parse(expression.replace(",", "").strip(), mode="eval"))


def budget_report(store: ExpenseStore, user_id: str, month: Optional[str] = None) -> dict:
    summary = store.summary(user_id, month)
    budgets = store.get_budgets(user_id)
    rows = []
    for cat, limit in budgets.items():
        spent = summary["by_category"].get(cat, 0.0)
        pct = round(spent / limit * 100, 1)
        rows.append({"category": cat, "spent": spent, "limit": limit, "used_pct": pct,
                     "status": "OVER" if pct > 100 else "WARNING" if pct >= 80 else "OK"})
    unbudgeted = {c: v for c, v in summary["by_category"].items() if c not in budgets}
    return {"month": summary["month"], "total_spent": summary["total"], "budgets": rows,
            "unbudgeted_spending": unbudgeted}


def make_tools(store: ExpenseStore, user_id: str, kb=None, chart_dir: Path = config.CHART_DIR) -> List:
    @tool
    def save_expense(merchant: str, total: float, category: str = "Other",
                     date: Optional[str] = None, note: str = "") -> str:
        """Save an expense the user told you about in chat. Categories: Food, Groceries, Transport,
        Bills & Utilities, Shopping, Health, Education, Entertainment, Rent, Other. date is YYYY-MM-DD (default today)."""
        exp = ExpenseIn(merchant=merchant, total=total, category=category, date=normalize_date(date), note=note)
        return json.dumps({"saved_id": store.add_expense(user_id, exp), "date": exp.date, "category": exp.category})

    @tool
    def query_expenses(start_date: Optional[str] = None, end_date: Optional[str] = None,
                       category: Optional[str] = None, merchant: Optional[str] = None) -> str:
        """List the user's expenses filtered by date range (YYYY-MM-DD), category or merchant text. Returns rows and their total."""
        rows = store.query(user_id, start_date, end_date, category, merchant, limit=50)
        slim = [{k: r[k] for k in ("id", "date", "merchant", "category", "total")} for r in rows]
        return json.dumps({"count": len(slim), "total": round(sum(r["total"] for r in rows), 2), "expenses": slim})

    @tool
    def spending_summary(month: Optional[str] = None) -> str:
        """Totals per category and per day for a month (YYYY-MM, default current month)."""
        return json.dumps(store.summary(user_id, month))

    @tool
    def calculator(expression: str) -> str:
        """Exact arithmetic, e.g. '(45000-32500)/30'. Always use this instead of mental maths."""
        try:
            return str(round(safe_eval(expression), 2))
        except Exception as exc:  # noqa: BLE001
            return f"error: {exc}"

    @tool
    def set_budget(category: str, monthly_limit: float) -> str:
        """Set or update the user's monthly budget limit (PKR) for a category."""
        try:
            b = BudgetIn(category=category, monthly_limit=monthly_limit)
        except ValueError as exc:
            return f"error: {exc}"
        store.set_budget(user_id, b.category, b.monthly_limit)
        return f"Budget for {b.category} set to {b.monthly_limit:,.0f} PKR/month"

    @tool
    def budget_advisor(month: Optional[str] = None) -> str:
        """Compare this month's spending with the user's budget limits; flags WARNING (>=80%) and OVER (>100%)."""
        return json.dumps(budget_report(store, user_id, month))

    @tool
    def generate_chart(kind: str = "category", month: Optional[str] = None) -> str:
        """Create a chart image. kind='category' (spend per category bar chart) or 'daily' (daily spending trend)."""
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        s = store.summary(user_id, month)
        data = s["by_category"] if kind == "category" else s["daily"]
        if not data:
            return json.dumps({"error": "no expenses for that month"})
        fig, ax = plt.subplots(figsize=(7, 4))
        if kind == "category":
            ax.barh(list(data)[::-1], list(data.values())[::-1], color="#2e7d32")
            ax.set_xlabel("PKR")
        else:
            ax.plot([d[8:] for d in data], list(data.values()), marker="o", color="#2e7d32")
            ax.set_xlabel("Day of month"); ax.set_ylabel("PKR")
        ax.set_title(f"{'Spending by category' if kind == 'category' else 'Daily spending'} - {s['month']}")
        fig.tight_layout()
        chart_dir.mkdir(parents=True, exist_ok=True)
        name = f"{user_id}_{kind}_{s['month']}_{uuid.uuid4().hex[:6]}.png"
        fig.savefig(chart_dir / name, dpi=110)
        plt.close(fig)
        return json.dumps({"chart": name})

    tools = [save_expense, query_expenses, spending_summary, calculator, set_budget, budget_advisor, generate_chart]

    if kb is not None:
        @tool
        def knowledge_search(query: str) -> str:
            """Search the personal-finance knowledge base (budgeting rules, saving tips, Pakistan context). Use before giving advice."""
            return "\n---\n".join(kb.search(query))
        tools.append(knowledge_search)

    if config.ENABLE_WEB_SEARCH:
        @tool
        def web_search(query: str) -> str:
            """Web search for current prices or currency rates (PKR). Cite what you found."""
            try:
                from duckduckgo_search import DDGS
                hits = DDGS().text(query, max_results=3)
                return "\n".join(f"{h['title']}: {h['body']} ({h['href']})" for h in hits) or "no results"
            except Exception as exc:  # noqa: BLE001
                return f"web search unavailable: {exc}"
        tools.append(web_search)
    return tools
