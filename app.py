"""Mini ChatGPT for CreateHQ employees.  Run:  uv run streamlit run app.py

Branch 05: chats and memories are saved. Refresh, restart, open a new chat:
the assistant still knows you.
"""
from __future__ import annotations

import uuid

import streamlit as st

from harness_demo.agent import build_agent
from harness_demo.mcp_tools import mcp_status
from harness_demo.memory import facts, save_thread, threads
from harness_demo.models import describe, get_model
from harness_demo.persistence import open_state
from harness_demo.run import stream_run, thread
from harness_demo.user_context import DEMO_USERS

st.set_page_config(page_title="Mini ChatGPT · CreateHQ", page_icon="💬")
S = st.session_state


@st.cache_resource
def system():
    """One agent and one set of databases for the whole server process."""
    state = open_state()
    return build_agent(checkpointer=state.checkpointer, store=state.store), state


agent, state = system()
user = DEMO_USERS[st.sidebar.selectbox("Signed in as", list(DEMO_USERS))]
st.sidebar.caption(f"Model: {describe(get_model())}")

# ---------------------------------------------------------------- chats
mine = threads(state.store, user.user_id)
if st.sidebar.button("➕ New chat", use_container_width=True) or \
        S.get("user") != user.user_id or "thread" not in S:
    S.thread, S.user = uuid.uuid4().hex, user.user_id
ids = [S.thread] + [t["id"] for t in mine if t["id"] != S.thread]
names = {t["id"]: t["title"] for t in mine}
S.thread = st.sidebar.radio("Chats", ids, format_func=lambda i: names.get(
    i, "New chat"), index=0)
cfg = thread(S.thread)

with st.sidebar.expander(f"Memory · {len(facts(state.store, user.user_id))} facts"):
    for f in facts(state.store, user.user_id):
        col, rm = st.columns([5, 1])
        col.write(f"• {f['fact']}")
        if rm.button("✕", key=f"forget-{f['key']}"):
            state.store.delete(("memories", user.user_id), f["key"])
            st.rerun()
with st.sidebar.expander("Connections (MCP)"):
    for srv in mcp_status():
        st.write(("🟢 " if srv.ok else "🔴 ") + srv.name, ", ".join(srv.tools)
                 or srv.error)

st.title("💬 Mini ChatGPT")
st.caption(f"Branch 05 · memory · signed in as {user.name} ({user.role})")

# ---------------------------------------------------------------- history (from the checkpointer)
saved = agent.get_state(cfg).values.get("messages", [])
for m in saved:
    if m.type == "human" or (m.type == "ai" and m.content):
        st.chat_message("user" if m.type == "human" else "assistant") \
            .markdown(m.text)

# ---------------------------------------------------------------- one turn
if prompt := st.chat_input("Ask about leave, people, news, or tell me about you…"):
    st.chat_message("user").markdown(prompt)
    if not saved:
        save_thread(state.store, user.user_id, S.thread, prompt)
    steps, answer = [], ""
    with st.chat_message("assistant"):
        status, box = st.status("Working…", expanded=True), st.empty()
        # only the new message: the checkpointer already has the rest
        for ev in stream_run(agent, {"messages": [("user", prompt)]},
                             context=user, config=cfg):
            if ev.kind == "step":
                steps.append(ev.text)
                status.write(ev.text)
            elif ev.kind == "token":
                answer += ev.text
                box.markdown(answer + "▌")
        status.update(label=f"Done · {len(steps)} steps", state="complete",
                      expanded=False)
        box.markdown(answer)
