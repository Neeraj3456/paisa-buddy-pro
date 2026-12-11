"""Agent loop test with a scripted fake LLM (no network)."""
from langchain_core.messages import AIMessageChunk

from pipeline.agent import PaisaAgent


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def bind_tools(self, tools):
        return self

    def stream(self, messages):
        self.calls += 1
        if self.calls == 1:
            yield AIMessageChunk(content="", tool_calls=[
                {"name": "calculator", "args": {"expression": "2+2"}, "id": "c1"}])
        else:
            yield AIMessageChunk(content="Answer is 4")


def test_agent_calls_tool_then_answers(store):
    agent = PaisaAgent(store, kb=None, llm=FakeLLM())
    events = list(agent.stream("u", "s", "2+2?"))
    kinds = [e["type"] for e in events]
    assert kinds == ["tool", "token", "done"]
    assert events[1]["text"] == "Answer is 4"
    assert len(agent.history["u:s"]) == 2  # memory keeps human + final answer only
