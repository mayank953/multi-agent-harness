"""Mini ChatGPT for CreateHQ employees.  Run:  uv run streamlit run app.py

Branch 04: the agent inside a harness: limits, retries, guardrails, hooks.
"""
from __future__ import annotations

import streamlit as st

from harness_demo.agent import build_agent
from harness_demo.mcp_tools import mcp_status
from harness_demo.models import describe, get_model
from harness_demo.run import stream_run
from harness_demo.user_context import DEMO_USERS

st.set_page_config(page_title="Mini ChatGPT · CreateHQ", page_icon="💬")
S = st.session_state
S.setdefault("messages", [])                 # this chat's history

if "agent" not in S:
    S.agent = build_agent()
user = DEMO_USERS[st.sidebar.selectbox("Signed in as", list(DEMO_USERS))]
st.sidebar.caption(f"Model: {describe(get_model())}")
if st.sidebar.button("➕ New chat", use_container_width=True):
    S.messages = []
with st.sidebar.expander("Connections (MCP)"):
    for srv in mcp_status():
        st.write(("🟢 " if srv.ok else "🔴 ") + srv.name, ", ".join(srv.tools)
                 or srv.error)

st.title("💬 Mini ChatGPT")
st.caption(f"Branch 04 · agent + harness · signed in as {user.name} ({user.role})")


def show(m):
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        for step in m.get("steps", []):
            st.caption(step)


for m in S.messages:
    show(m)

if prompt := st.chat_input("Ask about leave, people, news, maths…"):
    S.messages.append({"role": "user", "content": prompt})
    show(S.messages[-1])
    history = [(m["role"], m["content"]) for m in S.messages]
    steps, answer = [], ""
    with st.chat_message("assistant"):
        status, box = st.status("Working…", expanded=True), st.empty()
        for ev in stream_run(S.agent, {"messages": history}, context=user):
            if ev.kind == "step":
                steps.append(ev.text)
                status.write(ev.text)
            elif ev.kind == "token":
                answer += ev.text
                box.markdown(answer + "▌")
        status.update(label=f"Done · {len(steps)} steps", state="complete",
                      expanded=False)
        box.markdown(answer)
    S.messages.append({"role": "assistant", "content": answer, "steps": steps})
