"""Every stage and every harness layer, on the fake model (offline)."""
import pytest
from langchain.messages import AIMessage
from langgraph.types import Command

from harness_demo import stages
from harness_demo.config import Settings
from harness_demo.middleware import harness
from harness_demo.models import get_model
from harness_demo.tools import OUTBOX, calculator

from .conftest import cfg


def ask(agent, text, thread="t", user=None):
    kw = {"context": user} if user else {}
    return agent.invoke({"messages": [("user", text)]}, cfg(thread), **kw)


def tool_calls(out):
    return [c["name"] for m in out["messages"] if isinstance(m, AIMessage)
            for c in m.tool_calls]


# ---------------------------------------------------------------- tools
def test_calculator_is_exact_and_refuses_code():
    assert calculator.invoke({"expression": "24 * 0.8 + 5"}) == "24.2"
    with pytest.raises(ValueError):
        calculator.invoke({"expression": "__import__('os')"})


# ---------------------------------------------------------------- v0 / v1
def test_v0_is_one_model_call():
    answer = stages.mini_gpt(get_model(), [{"role": "user", "content": "hi"}])
    assert "hi" in answer


def test_v1_loop_calls_a_tool_then_answers():
    out = stages.build_v1().invoke(
        {"messages": [("user", "How much annual leave?")]})
    assert [m.type for m in out["messages"]] == ["human", "ai", "tool", "ai"]
    assert "24 days" in out["messages"][-1].content


# ---------------------------------------------------------------- v2 harness
def test_harness_has_every_layer_in_order():
    names = [type(m).__name__ for m in harness(get_model(), "p", Settings())]
    assert names[1:] == [
        "PIIMiddleware", "ModelCallLimitMiddleware", "ToolCallLimitMiddleware",
        "ModelRetryMiddleware", "ToolRetryMiddleware", "ToolErrorMiddleware",
        names[7], "ContextEditingMiddleware", "SummarizationMiddleware"]


def test_fallback_model_is_added_only_when_configured():
    layers = harness(get_model(), "p", Settings(backup_model="fake"))
    assert type(layers[-1]).__name__ == "ModelFallbackMiddleware"


def test_v2_redacts_card_numbers(mayank):
    out = ask(stages.build_v2(), "calculate 2 + 2, card 4111 1111 1111 1111",
              user=mayank)
    assert "[REDACTED_CREDIT_CARD]" in out["messages"][0].content


def test_v2_tool_errors_become_messages(mayank):
    out = ask(stages.build_v2(), "calculate 2 * (3 + 4", user=mayank)
    assert "calculator failed" in out["messages"][-2].content


def test_v2_permission_aware_search(mayank, alex):
    agent = stages.build_v2()
    employee = ask(agent, "What are the salary bands?", "e", mayank)
    hr = ask(agent, "What are the salary bands?", "h", alex)
    assert "can access" in employee["messages"][-1].content
    assert "Engineer II" in hr["messages"][-1].content


def test_v2_long_term_memory_across_threads(mayank):
    agent = stages.build_v2()
    ask(agent, "Remember that I prefer short answers", "one", mayank)
    out = ask(agent, "What do you know about me?", "two", mayank)
    assert "short answers" in out["messages"][-1].content


def test_v2_short_term_memory_per_thread(mayank):
    agent = stages.build_v2()
    ask(agent, "hello", "same", mayank)
    out = ask(agent, "what about sick leave?", "same", mayank)
    assert sum(m.type == "human" for m in out["messages"]) == 2


# ---------------------------------------------------------------- v3 approval
def test_v3_waits_for_a_human_then_sends(mayank):
    agent = stages.build_v3()
    out = ask(agent, "send an email to hr@brightline.example", "a", mayank)
    assert out["__interrupt__"] and not OUTBOX
    agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}),
                 cfg("a"), context=mayank)
    assert OUTBOX[-1]["to"] == "hr@brightline.example"
    assert OUTBOX[-1]["from"] == mayank.email  # sender from context


def test_v3_human_can_edit_before_sending(mayank):
    agent = stages.build_v3()
    ask(agent, "send an email to hr@brightline.example", "b", mayank)
    edited = {"type": "edit", "edited_action": {"name": "send_email", "args": {
        "to": "hr@brightline.example", "subject": "Hi", "body": "Edited"}}}
    agent.invoke(Command(resume={"decisions": [edited]}), cfg("b"),
                 context=mayank)
    assert OUTBOX[-1]["body"] == "Edited"


def test_v3_reject_sends_nothing(mayank):
    agent = stages.build_v3()
    ask(agent, "send an email to hr@brightline.example", "c", mayank)
    agent.invoke(Command(resume={"decisions": [{"type": "reject"}]}),
                 cfg("c"), context=mayank)
    assert not OUTBOX


def test_hook_blocks_outside_addresses_even_if_approved(mayank):
    agent = stages.build_v3()
    ask(agent, "send an email to someone@gmail.com", "d", mayank)
    out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}),
                       cfg("d"), context=mayank)
    assert "Blocked by policy" in out["messages"][-2].content and not OUTBOX


# ---------------------------------------------------------------- v4 multi-agent
@pytest.mark.parametrize("question,specialist,expect", [
    ("What is the hotel limit per night?", "ask_docs_agent", "$220"),
    ("Who is Sam?", "ask_people_agent", "Platform"),       # via MCP
    ("Any news this week?", "ask_web_agent", "offline"),
])
def test_v4_supervisor_delegates(mayank, question, specialist, expect):
    out = ask(stages.build_v4(), question, question, mayank)
    assert tool_calls(out) == [specialist]
    assert expect in out["messages"][-1].content


def test_v4_identity_flows_to_the_specialist(alex, mayank):
    agent = stages.build_v4()
    assert "Engineer II" in ask(agent, "salary bands?", "x", alex
                                )["messages"][-1].content
    assert "Engineer II" not in ask(agent, "salary bands?", "y", mayank
                                    )["messages"][-1].content


def test_v4_supervisor_can_plan_with_todos():
    tools = stages.build_v4().get_graph().nodes["tools"].data.tools_by_name
    assert "write_todos" in tools  # added by TodoListMiddleware


# ---------------------------------------------------------------- v5 reliability
def test_v5_traces_every_step_and_survives_a_restart(tmp_path, mayank):
    db = str(tmp_path / "durable.sqlite")
    first = stages.build_v5(db_path=db)
    ask(first.agent, "How much annual leave?", "durable", mayank)
    assert [e["step"] for e in first.trace.events] == [
        "model", "tool:ask_docs_agent", "model"]
    again = stages.build_v5(db_path=db)          # a new process, same file
    state = again.agent.get_state(cfg("durable"))
    assert len(state.values["messages"]) == 4


def test_v5_memory_is_durable_too(tmp_path, mayank):
    db = str(tmp_path / "durable.sqlite")
    ask(stages.build_v5(db_path=db).agent, "Remember that I like tea",
        "m1", mayank)
    out = ask(stages.build_v5(db_path=db).agent, "What do you know about me?",
              "m2", mayank)
    assert "tea" in out["messages"][-1].content
