"""The agent loop, the tools and who-is-asking (fake model, offline)."""
from harness_demo.agent import build_agent
from harness_demo.run import final_answer, thread
from harness_demo.tools import calculator
from harness_demo.user_context import DEMO_USERS

MAYANK, ALEX = DEMO_USERS["mayank"], DEMO_USERS["alex"]


def ask(text, user=MAYANK, agent=None):
    agent = agent or build_agent()
    return final_answer(agent, {"messages": [("user", text)]}, context=user)


def test_answers_from_company_docs():
    assert "24 days" in ask("How many days of annual leave do I get?")


def test_calculator_is_exact():
    assert calculator.invoke({"expression": "24 * 3 + 5"}) == "77"
    assert "77" in ask("How much is 24 * 3 + 5?")


def test_hr_only_docs_are_filtered_before_ranking():
    q = "What are the salary bands?"
    assert "salary" not in ask(q, MAYANK).lower().split("found:", 1)[-1][:80]
    assert "band" in ask(q, ALEX).lower()


def test_small_talk_uses_no_tool():
    out = build_agent().invoke({"messages": [("user", "Hi there!")]},
                               thread(), context=MAYANK)
    assert not any(m.type == "tool" for m in out["messages"])
