import json

import pytest
from pydantic import ValidationError

from pipeline.schemas import BudgetIn, ExpenseIn, Receipt
from pipeline.store import month_range
from pipeline.tools import budget_report, make_tools, safe_eval


def exp(total=1000, cat="Food", date="2026-12-03", merchant="KFC"):
    return ExpenseIn(merchant=merchant, total=total, category=cat, date=date)


def test_receipt_normalises_fields():
    r = Receipt(merchant=" ", date="03/12/2026", total=250, category="food")
    assert (r.merchant, r.date, r.category) == ("Unknown", "2026-12-03", "Food")
    assert Receipt(total=1, category="weird").category == "Other"
    with pytest.raises(ValidationError):
        Receipt(total=-5)


def test_budget_validation():
    assert BudgetIn(category="rent", monthly_limit=5).category == "Rent"
    with pytest.raises(ValidationError):
        BudgetIn(category="Yachts", monthly_limit=5)


def test_month_range():
    assert month_range("2026-02") == ("2026-02-01", "2026-02-28")
    assert month_range("2026-12") == ("2026-12-01", "2026-12-31")


def test_store_isolated_per_user(store):
    store.add_expense("a", exp(500))
    store.add_expense("b", exp(900))
    assert [e["total"] for e in store.query("a")] == [500]
    assert store.summary("b", "2026-12")["total"] == 900
    assert not store.delete_expense("a", store.query("b")[0]["id"])


def test_store_filters(store):
    store.add_expense("u", exp(100, "Food", "2026-12-01", "KFC"))
    store.add_expense("u", exp(200, "Transport", "2026-12-05", "Careem"))
    assert len(store.query("u", category="food")) == 1
    assert store.query("u", merchant="care")[0]["merchant"] == "Careem"
    assert len(store.query("u", start="2026-12-02")) == 1


@pytest.mark.parametrize("expr,val", [("2+3*4", 14), ("(45000-32500)/30", 416.6666666666667), ("1,000*2", 2000)])
def test_calculator(expr, val):
    assert safe_eval(expr) == pytest.approx(val)


@pytest.mark.parametrize("bad", ["__import__('os')", "2**999", "abs(1)", "a+1"])
def test_calculator_rejects_unsafe(bad):
    with pytest.raises(Exception):
        safe_eval(bad)


def test_budget_report_flags(store):
    store.add_expense("u", exp(9000, "Food", "2026-12-02"))
    store.add_expense("u", exp(500, "Transport", "2026-12-02"))
    store.set_budget("u", "Food", 10000)
    store.set_budget("u", "Transport", 400)
    rep = {b["category"]: b["status"] for b in budget_report(store, "u", "2026-12")["budgets"]}
    assert rep == {"Food": "WARNING", "Transport": "OVER"}


def test_tools_bound_to_user_and_save(store, tmp_path):
    tools = {t.name: t for t in make_tools(store, "u1", chart_dir=tmp_path)}
    tools["save_expense"].invoke({"merchant": "Imtiaz", "total": 3200, "category": "Groceries", "date": "2026-12-04"})
    assert store.query("u1")[0]["merchant"] == "Imtiaz"
    assert store.query("other") == []
    out = json.loads(tools["generate_chart"].invoke({"kind": "category", "month": "2026-12"}))
    assert (tmp_path / out["chart"]).is_file()
    assert tools["calculator"].invoke({"expression": "10/4"}) == "2.5"
