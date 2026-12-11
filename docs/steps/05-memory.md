# 05 · Memory

**Where it fits:** Context & memory and State layers.

## Why the old memory "didn't work"
The first version only saved a fact when you literally said "remember…", each stage kept its own in-memory store (lost on restart or when switching), and recall put any five facts in the prompt, not the relevant ones. Now:

| | Short-term memory | Long-term memory |
|---|---|---|
| What | every message of one chat | facts about you, across all chats |
| Where | **checkpointer**, per `thread_id` (`SqliteSaver`) | **store**, per user (`SqliteStore`, namespace `("memories", user_id)`) |
| Written | automatically, every step | **automatically after each turn**: a small model extracts lasting facts from your message (`make_memory_writer`, an `@after_agent` hook), plus `remember` when you ask |
| Read | the agent loads the thread | **before every model call**: the most relevant facts go into the prompt (`make_profile`) |
| Survives restart | yes (SQLite file) | yes (SQLite file) |
| You control it | New chat | `recall`, `forget`, and ✕ in the Memory panel |

Design choices worth discussing:
- **Cost:** extraction is an extra model call, so it only runs when your message says "I / my / me", and can use a cheaper `MEMORY_MODEL`.
- **Privacy:** facts are keyed by user; Alex never sees Mayank's. The user can see and delete everything.
- **Relevance:** we rank by shared words. Production would use semantic search with an embedding index on the store.
- The app now sends **only the new message**; the checkpointer holds the history (compare branch 02, where the screen resent everything).

## Try it
```bash
uv run streamlit run app.py
uv run python learn/05_memory.py
```
1. Chat A: *I work on the Platform team and I prefer short answers.* (No "remember".)
2. ➕ New chat. Ask: *Which team am I on?*
3. Open the Memory panel; delete a fact with ✕. Restart the app: chats and facts are still there.
4. Switch to Alex: Alex's memory is empty.

## Still missing
It can't take actions yet, and nothing screens what goes in or comes out. Next: guardrails and human approval.
