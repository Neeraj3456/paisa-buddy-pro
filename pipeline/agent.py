"""Streaming, tool-calling agent (LangChain `bind_tools` loop with per-session memory)."""
import json
from collections import defaultdict
from datetime import date
from typing import Dict, Iterator, List

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from pipeline.store import ExpenseStore
from pipeline.tools import make_tools

SYSTEM = """You are Paisa Buddy Pro, a friendly personal-finance agent for people in Pakistan. Today is {today}.
Amounts are in PKR (Rs.). Reply in the user's own style: English, Roman Urdu, or a mix. Keep answers short and concrete.

Rules:
- Never do arithmetic yourself: use `calculator`, `spending_summary` or `query_expenses`.
- For any question about the user's spending, call a tool first; never guess or invent expenses.
- To log an expense from chat, call `save_expense` (ask only if the amount is missing).
- Before giving saving/budgeting advice call `knowledge_search`; use `budget_advisor` for budget status.
- Offer or create a chart with `generate_chart` when showing trends or breakdowns.
- Use `web_search` only for current prices or exchange rates and say where the number came from.
- You are not a licensed financial advisor; keep advice general."""

MAX_STEPS = 6
MAX_HISTORY = 20


def text_of(content) -> str:
    """Gemini may return a string or a list of content parts."""
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content or [])


class PaisaAgent:
    def __init__(self, store: ExpenseStore, kb=None, llm=None):
        self.store, self.kb, self._llm = store, kb, llm
        self.history: Dict[str, List] = defaultdict(list)

    @property
    def llm(self):
        if self._llm is None:
            from pipeline.vision import get_llm
            self._llm = get_llm(temperature=0.2)
        return self._llm

    def stream(self, user_id: str, session_id: str, message: str) -> Iterator[dict]:
        key = f"{user_id}:{session_id}"
        tools = make_tools(self.store, user_id, self.kb)
        by_name = {t.name: t for t in tools}
        llm = self.llm.bind_tools(tools)
        messages = [SystemMessage(SYSTEM.format(today=date.today().isoformat())),
                    *self.history[key], HumanMessage(message)]
        final_text = ""
        for _ in range(MAX_STEPS):
            full = None
            for chunk in llm.stream(messages):
                full = chunk if full is None else full + chunk
                if t := text_of(chunk.content):
                    final_text += t
                    yield {"type": "token", "text": t}
            ai = AIMessage(content=full.content, tool_calls=full.tool_calls)
            messages.append(ai)
            if not ai.tool_calls:
                break
            final_text = ""
            for call in ai.tool_calls:
                yield {"type": "tool", "name": call["name"], "args": call["args"]}
                try:
                    out = str(by_name[call["name"]].invoke(call["args"]))
                except Exception as exc:  # noqa: BLE001 - let the model recover from tool errors
                    out = f"error: {exc}"
                if call["name"] == "generate_chart":
                    try:
                        yield {"type": "chart", "url": f"/charts/{json.loads(out)['chart']}"}
                    except (ValueError, KeyError):
                        pass
                messages.append(ToolMessage(content=out, tool_call_id=call["id"]))
        self.history[key] = (self.history[key] + [HumanMessage(message), AIMessage(final_text)])[-MAX_HISTORY:]
        yield {"type": "done"}
