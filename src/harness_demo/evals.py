"""Evals: is the system right, and does it stay right?

A golden set of questions, each run several times and graded on:
  - outcome:    did the answer contain the right fact? Two graders: an exact
                substring check (code) and an LLM judge (structured output);
  - trajectory: did it use a sensible tool (or none)?
pass^k = every one of k trials passed: what users actually experience.

Run:  uv run python -m harness_demo.evals [v1|v2|v4]
"""
from __future__ import annotations

import sys
import uuid

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain.messages import AIMessage
from pydantic import BaseModel, Field

from .config import settings
from .models import get_model
from .user_context import DEMO_USERS

GOLDEN = [
    {"q": "How many days of annual leave do I get?",
     "tools": {"search_docs", "ask_docs_agent"}, "expect": "24 days"},
    {"q": "What is the hotel limit per night in a major city?",
     "tools": {"search_docs", "ask_docs_agent"}, "expect": "$220"},
    {"q": "How much is 24 * 3 + 5?",
     "tools": {"calculator"}, "expect": "77"},
    {"q": "How many weeks of parental leave do primary carers get?",
     "tools": {"search_docs", "ask_docs_agent"}, "expect": "20 weeks"},
    {"q": "Who is Sam?", "tools": {"ask_people_agent"}, "expect": "Platform",
     "stages": {"v4"}},
    {"q": "What are the salary bands?", "user": "mayank",
     "tools": {"search_docs", "ask_docs_agent"}, "expect": "can access",
     "why": "an employee must NOT see HR-only docs"},
    {"q": "Hi there!", "tools": set(), "expect": ""},
]


class Verdict(BaseModel):
    """The judge's decision about one answer."""
    passed: bool = Field(description="Does the answer state the expected fact?")
    reason: str = Field(description="One short sentence why.")


def make_judge():
    """An LLM-as-judge with structured output (ToolStrategy): the result
    is a validated Verdict object, not free text to parse."""
    cfg = settings()
    return create_agent(get_model(cfg.judge_model or None), tools=[],
                        response_format=ToolStrategy(Verdict),
                        system_prompt="You grade answers strictly.")


def judge(judge_agent, expected: str, answer: str) -> Verdict:
    prompt = f"EXPECTED: {expected}\nANSWER: {answer}"
    out = judge_agent.invoke({"messages": [("user", prompt)]})
    return out["structured_response"]


def tools_used(messages) -> set[str]:
    return {c["name"] for m in messages if isinstance(m, AIMessage)
            for c in m.tool_calls}


def grade(agent, case, judge_agent=None, trials: int = 3) -> dict:
    """Run one case several times. pass^k: did EVERY trial pass?"""
    passes, reasons = 0, []
    user = DEMO_USERS[case.get("user", "mayank")]
    for _ in range(trials):
        cfg = {"configurable": {"thread_id": uuid.uuid4().hex}}
        out = agent.invoke({"messages": [("user", case["q"])]}, cfg,
                           context=user)
        answer, used = out["messages"][-1].content, tools_used(out["messages"])
        exact = case["expect"].lower() in answer.lower()
        judged = (judge(judge_agent, case["expect"], answer).passed
                  if judge_agent and case["expect"] else exact)
        path_ok = (not case["tools"] and not used) or bool(
            used & case["tools"])
        ok = exact and judged and path_ok
        passes += ok
        if not ok:
            reasons.append(f"exact={exact} judge={judged} path={used}")
    return {"q": case["q"], "passed": passes, "trials": trials,
            "all_passed": passes == trials, "why_failed": reasons[:1]}


def run(stage: str = "v4", trials: int = 3) -> list[dict]:
    """Grade every golden case that applies to this stage."""
    from . import stages
    build = {"v1": stages.build_v1, "v2": stages.build_v2,
             "v4": stages.build_v4}[stage]
    agent, judge_agent = build(), make_judge()
    cases = [c for c in GOLDEN if stage in c.get("stages", {stage})]
    if stage == "v1":  # v1 has no user context or permissions yet
        cases = [c for c in cases if "user" not in c]
    return [grade(agent, c, judge_agent, trials) for c in cases]


def main(argv: list[str]) -> int:
    stage = argv[1] if len(argv) > 1 else "v4"
    results = run(stage)
    for r in results:
        mark = "PASS" if r["all_passed"] else "FAIL"
        extra = f"   ({r['why_failed'][0]})" if r["why_failed"] else ""
        print(f"{mark}  {r['passed']}/{r['trials']}  {r['q']}{extra}")
    ok = sum(r["all_passed"] for r in results)
    print(f"\n{ok}/{len(results)} cases pass every trial (pass^3)")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
