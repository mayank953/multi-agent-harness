"""Mini ChatGPT for Brightline employees: the Streamlit front end.

One chat screen, six stages (sidebar). Each stage adds one layer of the
harness. Run:  uv run streamlit run app.py
"""
from __future__ import annotations

import uuid

import streamlit as st
from langchain.messages import AIMessage, AIMessageChunk, ToolMessage
from langgraph.types import Command

from harness_demo import stages
from harness_demo.models import describe, get_model
from harness_demo.tools import OUTBOX
from harness_demo.user_context import DEMO_USERS

st.set_page_config(page_title="Mini ChatGPT · Brightline", page_icon="💬")
S = st.session_state


# ---------------------------------------------------------------- agents
@st.cache_resource
def durable_system():
    """v5 keeps one SQLite connection for the whole server process."""
    return stages.build_v5(get_model())


def agent_for(stage: str):
    if stage == "v5":
        return durable_system().agent
    key = f"agent_{stage}"
    if key not in S:
        build = {"v1": stages.build_v1, "v2": stages.build_v2,
                 "v3": stages.build_v3, "v4": stages.build_v4}[stage]
        S[key] = build(get_model())
    return S[key]


# ---------------------------------------------------------------- sidebar
label = st.sidebar.radio("Stage", list(stages.STAGES))
stage = stages.STAGES[label]
user_id = st.sidebar.selectbox("Signed in as", list(DEMO_USERS))
user = DEMO_USERS[user_id]
S.setdefault("threads", {})          # (stage, user) -> [{id, title}]
S.setdefault("chats", {})            # thread_id -> [display messages]
S.setdefault("pending", {})          # thread_id -> interrupt requests
mine = S.threads.setdefault((stage, user_id), [])

if st.sidebar.button("➕ New chat", use_container_width=True) or not mine:
    mine.insert(0, {"id": uuid.uuid4().hex, "title": "New chat"})
titles = [f"{t['title']} · {t['id'][:4]}" for t in mine]
pick = st.sidebar.radio("Chats", range(len(mine)),
                        format_func=lambda i: titles[i])
thread = mine[pick]
cfg = {"configurable": {"thread_id": thread["id"]}}
chat = S.chats.setdefault(thread["id"], [])

st.sidebar.caption(f"Model: {describe(get_model())}")
st.title("💬 Mini ChatGPT")
st.caption(f"{label} · signed in as {user.name} ({user.role})")


# ---------------------------------------------------------------- history
def show(msg):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        for step in msg.get("steps", []):
            st.caption(step)


for m in chat:
    show(m)


# ---------------------------------------------------------------- one run
def step_line(m) -> str | None:
    if isinstance(m, AIMessage) and m.tool_calls:
        return " · ".join(f"🔧 {c['name']}({c['args']})" for c in m.tool_calls)
    if isinstance(m, ToolMessage):
        return f"↩ {m.name}: {str(m.content)[:160]}"
    return None


def run(payload):
    """Stream one run: steps appear live, the answer streams in."""
    agent, steps, answer = agent_for(stage), [], ""
    with st.chat_message("assistant"):
        status = st.status("Working…", expanded=True)
        box = st.empty()
        for mode, chunk in agent.stream(payload, cfg, context=user,
                                        stream_mode=["updates", "messages"]):
            if mode == "messages":
                token, meta = chunk
                if isinstance(token, AIMessageChunk | AIMessage) and \
                        meta.get("langgraph_node") == "model" and token.text:
                    answer += token.text
                    box.markdown(answer + "▌")
            elif "__interrupt__" in chunk:
                S.pending[thread["id"]] = chunk["__interrupt__"][0].value
            else:
                for update in chunk.values():
                    for m in (update or {}).get("messages", []):
                        line = step_line(m)
                        if line:
                            steps.append(line)
                            status.write(line)
        status.update(label=f"Done · {len(steps)} steps", state="complete",
                      expanded=False)
    if thread["id"] not in S.pending:
        final = agent.get_state(cfg).values["messages"][-1].content \
            if agent.checkpointer else answer
        chat.append({"role": "assistant", "content": final or answer,
                     "steps": steps})
    st.rerun()


# ---------------------------------------------------------------- approval
pending = S.pending.get(thread["id"])
if pending:
    with st.chat_message("assistant"):
        st.warning("Approval needed before this action runs:")
        action = pending["action_requests"][0]
        st.code(f"{action['name']}({action['args']})")
        body = st.text_area("Edit the email body (optional)",
                            action["args"].get("body", ""))
        a, e, r = st.columns(3)
        decision = None
        if a.button("✅ Approve"):
            decision = {"type": "approve"}
        if e.button("✏️ Send edited"):
            decision = {"type": "edit", "edited_action": {
                "name": action["name"],
                "args": {**action["args"], "body": body}}}
        if r.button("❌ Reject"):
            decision = {"type": "reject", "message": "The user said no."}
        if decision:
            S.pending.pop(thread["id"])
            run(Command(resume={"decisions": [decision]}))

# ---------------------------------------------------------------- input
prompt = st.chat_input("Ask about leave, expenses, people, news, maths…",
                       disabled=bool(pending))
if prompt:
    chat.append({"role": "user", "content": prompt})
    if thread["title"] == "New chat":
        thread["title"] = prompt[:28]
    show(chat[-1])
    if stage == "v0":
        history = [{"role": m["role"], "content": m["content"]}
                   for m in chat]
        chat.append({"role": "assistant",
                     "content": stages.mini_gpt(get_model(), history)})
        st.rerun()
    run({"messages": [("user", prompt)]})

# ---------------------------------------------------------------- panels
if stage == "v5":
    events = durable_system().trace.events
    with st.sidebar.expander(f"Trace · {len(events)} steps"):
        st.dataframe(events[-20:], hide_index=True)
agent = agent_for(stage) if stage != "v0" else None
if agent is not None and getattr(agent, "store", None) is not None:
    facts = agent.store.search(("memories", user.user_id))
    with st.sidebar.expander(f"Memory · {len(facts)} facts"):
        for f in facts:
            st.write("•", f.value["fact"])
if OUTBOX:
    with st.sidebar.expander(f"Outbox · {len(OUTBOX)} sent"):
        st.json(OUTBOX)
