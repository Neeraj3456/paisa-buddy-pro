"""Streamlit UI: Chat | Upload Receipt | Dashboard. Talks to the FastAPI backend only."""
import json
import os
from datetime import date

import pandas as pd
import requests
import streamlit as st

API = os.getenv("API_URL", "http://127.0.0.1:8000")
CATEGORIES = ["Food", "Groceries", "Transport", "Bills & Utilities", "Shopping",
              "Health", "Education", "Entertainment", "Rent", "Other"]

st.set_page_config(page_title="Paisa Buddy Pro", page_icon="💰", layout="wide")
st.title("💰 Paisa Buddy Pro")
st.caption("AI receipt & budget agent — receipt photo → tracked expense → budget advice")

user = st.sidebar.text_input("Your ID", value="demo", help="Separates your data from other users (demo app, no password).")
H = {"X-User-Id": user}
st.session_state.setdefault("messages", [])
st.session_state.setdefault("draft", None)


def api(method, path, **kw):
    r = requests.request(method, f"{API}{path}", headers=H, timeout=120, **kw)
    if not r.ok:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise RuntimeError(detail)
    return r


def chat_events(msg):
    with requests.post(f"{API}/chat/stream", json={"message": msg, "session_id": user}, headers=H,
                       stream=True, timeout=180) as r:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                yield json.loads(line[6:])


tab_chat, tab_upload, tab_dash = st.tabs(["💬 Chat", "🧾 Upload Receipt", "📊 Dashboard"])

# ---------------- Chat ----------------
with tab_chat:
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["text"])
            for img in m.get("charts", []):
                st.image(img)
    if prompt := st.chat_input("e.g. Is mahine food pe kitna kharch hua?"):
        st.session_state.messages.append({"role": "user", "text": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            box, status, text, charts = st.empty(), st.empty(), "", []
            try:
                for ev in chat_events(prompt):
                    if ev["type"] == "token":
                        text += ev["text"]
                        box.markdown(text + "▌")
                    elif ev["type"] == "tool":
                        status.caption(f"🔧 using `{ev['name']}`…")
                    elif ev["type"] == "chart":
                        charts.append(api("GET", ev["url"]).content)
                    elif ev["type"] == "error":
                        text += f"\n\n⚠️ {ev['message']}"
            except Exception as exc:  # noqa: BLE001
                text += f"\n\n⚠️ {exc}"
            status.empty()
            box.markdown(text)
            for img in charts:
                st.image(img)
        st.session_state.messages.append({"role": "assistant", "text": text, "charts": charts})

# ---------------- Upload ----------------
with tab_upload:
    up = st.file_uploader("Receipt photo or payment screenshot", type=["jpg", "jpeg", "png", "webp"])
    with st.expander("Use camera instead"):
        cam = st.camera_input("Take a photo")
    img = up or cam
    if img:
        st.image(img, width=300)
        if st.button("🔍 Read receipt", type="primary"):
            with st.spinner("Reading receipt…"):
                try:
                    r = api("POST", "/receipts/extract", files={"file": (img.name, img.getvalue(), img.type)})
                    st.session_state.draft = r.json()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Could not read receipt: {exc}")
    d = st.session_state.draft
    if d:
        st.subheader("Check & confirm")
        c1, c2, c3 = st.columns(3)
        merchant = c1.text_input("Merchant", d["merchant"])
        when = c2.date_input("Date", date.fromisoformat(d["date"]))
        total = c3.number_input("Total (PKR)", min_value=0.0, value=float(d["total"]), step=10.0)
        cat = st.selectbox("Category", CATEGORIES, index=CATEGORIES.index(d["category"]))
        items = st.data_editor(pd.DataFrame(d["items"] or [{"name": "", "quantity": 1, "price": 0}]),
                               num_rows="dynamic", use_container_width=True)
        if st.button("✅ Save expense"):
            payload = {"merchant": merchant, "date": when.isoformat(), "total": total, "category": cat,
                       "currency": d["currency"], "items": items.dropna(subset=["name"]).to_dict("records")}
            try:
                api("POST", "/expenses", json=payload)
                st.session_state.draft = None
                st.success("Saved! Ask the chat about it or open the Dashboard.")
            except Exception as exc:  # noqa: BLE001
                st.error(str(exc))

# ---------------- Dashboard ----------------
with tab_dash:
    month = st.text_input("Month (YYYY-MM)", value=date.today().strftime("%Y-%m"))
    try:
        s = api("GET", "/summary", params={"month": month}).json()
        a, b = st.columns(2)
        a.metric("Total spent (PKR)", f"{s['total']:,.0f}")
        b.metric("Expenses", s["count"])
        for row in s["budget_report"]["budgets"]:
            msg = f"{row['category']}: {row['spent']:,.0f} / {row['limit']:,.0f} PKR ({row['used_pct']}%)"
            (st.error if row["status"] == "OVER" else st.warning if row["status"] == "WARNING" else st.success)(msg)
        if s["by_category"]:
            l, r_ = st.columns(2)
            l.subheader("By category")
            l.bar_chart(pd.Series(s["by_category"]))
            r_.subheader("Daily")
            r_.line_chart(pd.Series(s["daily"]))
        with st.expander("Set a budget"):
            bc, bl = st.columns(2)
            bcat = bc.selectbox("Category", CATEGORIES, key="bcat")
            blim = bl.number_input("Monthly limit (PKR)", min_value=100.0, value=10000.0, step=500.0)
            if st.button("Save budget"):
                api("PUT", "/budgets", json={"category": bcat, "monthly_limit": blim})
                st.rerun()
        rows = api("GET", "/expenses", params={"month": month}).json()
        if rows:
            st.dataframe(pd.DataFrame(rows).drop(columns=["items", "currency"]), use_container_width=True)
            del_id = st.number_input("Delete expense id", min_value=0, step=1)
            if st.button("🗑 Delete") and del_id:
                api("DELETE", f"/expenses/{int(del_id)}")
                st.rerun()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Dashboard unavailable: {exc}")
