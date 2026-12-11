"""Mini ChatGPT for CreateHQ employees.  Run:  uv run streamlit run app.py

Branch 01: one screen, one model, the answer streams in word by word.
"""
from __future__ import annotations

import streamlit as st

from harness_demo.chat import stream_reply
from harness_demo.models import describe, get_model

st.set_page_config(page_title="Mini ChatGPT · CreateHQ", page_icon="💬")
S = st.session_state
S.setdefault("messages", [])                 # this chat's history

model = get_model()
st.sidebar.caption(f"Model: {describe(model)}")
if st.sidebar.button("➕ New chat", use_container_width=True):
    S.messages = []

st.title("💬 Mini ChatGPT")
st.caption("Branch 01 · one model call per turn")

for m in S.messages:                         # show the chat so far
    st.chat_message(m["role"]).markdown(m["content"])

if prompt := st.chat_input("Ask anything…"):
    S.messages.append({"role": "user", "content": prompt})
    st.chat_message("user").markdown(prompt)
    with st.chat_message("assistant"):
        answer = st.write_stream(stream_reply(model, S.messages))
    S.messages.append({"role": "assistant", "content": answer})
