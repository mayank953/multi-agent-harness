"""Every lesson in learn/ runs, offline, and prints what it promises."""
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).parents[1]
EXPECT = {
    "01_chatbot.py": "bot:",
    "02_tool_by_hand.py": "answer: Here is what I found: 77",
    "03_agent_loop.py": "tool: [leave-policy.md",
    "04_middleware.py": "← result: 144",
    "05_memory.py": "chat B, turn 1: 2 messages",
    "06_approval.py": "outbox: ['hr@brightline.example']",
    "07_subagent.py": "$220",
    "08_mcp.py": "Lee · Security",
    "09_evals.py": "PASS How much is 24 * 3 + 5?",
}


@pytest.mark.parametrize("script", sorted(EXPECT))
def test_lesson_runs(script):
    env = {**os.environ, "MODEL": "fake"}
    out = subprocess.run([sys.executable, f"learn/{script}"], cwd=ROOT,
                         env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert EXPECT[script] in out.stdout, out.stdout
