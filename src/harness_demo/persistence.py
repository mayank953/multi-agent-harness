"""Where state lives. Two kinds, two stores.

    checkpointer  short-term: every message of every chat, per thread_id
    store         long-term: facts about each user, shared by all their chats

Both are SQLite files here, so chats and memories survive a restart. The
same interfaces have Postgres versions for production (branch 10).
"""
from __future__ import annotations

import pathlib
import sqlite3
from dataclasses import dataclass

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore

from .config import Settings, settings


@dataclass
class State:
    checkpointer: SqliteSaver
    store: SqliteStore


def open_state(cfg: Settings | None = None) -> State:
    """Open (and create if needed) the chat and memory databases."""
    chats = pathlib.Path((cfg or settings()).db_path)
    chats.parent.mkdir(parents=True, exist_ok=True)
    memory = chats.with_name(chats.stem + "-memory.sqlite")
    saver = SqliteSaver(sqlite3.connect(chats, check_same_thread=False))
    store = SqliteStore(sqlite3.connect(           # manages its own BEGIN
        memory, check_same_thread=False, isolation_level=None))
    store.setup()
    return State(saver, store)
