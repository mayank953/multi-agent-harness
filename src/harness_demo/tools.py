"""The agent's tools: its "hardware".

Each tool is a typed Python function with a docstring. The docstring is the
tool's description, and the model reads it to decide when to call the tool.
Tools that need to know who is asking take a `runtime: ToolRuntime`
argument; the model never sees it.
"""
from __future__ import annotations

import ast
import operator
import re
import uuid

import httpx
from langchain.tools import ToolRuntime, tool

from .config import settings
from .user_context import UserContext, current

OUTBOX: list[dict] = []  # demo: "sent" emails land here, not in a mailbox


STOPWORDS = {"the", "are", "what", "how", "many", "much", "does", "our",
             "can", "for", "with", "about", "get", "have", "and", "you"}


def _chunks(docs_dir):
    """Split every doc into sections (one per '## heading'), with access."""
    for path in sorted(docs_dir.glob("*.md")):
        text = path.read_text()
        access = "hr" if "<!-- access: hr -->" in text else "all"
        for part in re.split(r"\n(?=## )", text):
            body = [ln for ln in part.splitlines()
                    if ln.strip() and not ln.startswith(("#", "<!--"))]
            if not body:
                continue  # a title with no text answers nothing
            heads = [ln for ln in part.splitlines() if ln.startswith("#")]
            title = heads[0].lstrip("# ") if heads else path.stem
            yield path.name, title, part.strip(), access


@tool
def search_docs(query: str, runtime: ToolRuntime[UserContext]) -> str:
    """Search Brightline's internal docs (leave, expenses, security,
    product FAQ, HR). Use for any question about company policy."""
    role = current(runtime).role
    words = set(re.findall(r"[a-z]{3,}", query.lower())) - STOPWORDS
    scored = []
    for name, title, text, access in _chunks(settings().docs_dir):
        if access == "hr" and role != "hr":
            continue  # permission-aware retrieval: filter BEFORE ranking
        hits = sum(len(re.findall(rf"\b{w}", text.lower())) for w in words)
        if hits:
            scored.append((hits, name, title, text))
    if not scored:
        return "No matching section in the docs you can access."
    best = sorted(scored, reverse=True)[:2]
    return "\n\n".join(f"[{n} · {t}]\n{body}" for _, n, t, body in best)


@tool
def web_search(query: str) -> str:
    """Search the public web for recent news and facts."""
    key = settings().tavily_api_key
    if not key:
        return ("[offline: set TAVILY_API_KEY for real results] "
                f"No live web access, so no results for: {query}")
    r = httpx.post("https://api.tavily.com/search", timeout=20,
                   json={"api_key": key, "query": query, "max_results": 3})
    r.raise_for_status()
    return "\n".join(f"- {x['title']}: {x['content'][:200]} ({x['url']})"
                     for x in r.json().get("results", []))


OPS = {ast.Add: operator.add, ast.Sub: operator.sub,
       ast.Mult: operator.mul, ast.Div: operator.truediv}


@tool
def calculator(expression: str) -> str:
    """Do exact arithmetic, e.g. '24 * 0.8 + 5'. Only + - * / and numbers."""
    def ev(node):
        num = isinstance(node, ast.Constant)
        if num and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            return OPS[type(node.op)](ev(node.left), ev(node.right))
        raise ValueError("Only + - * / and numbers are allowed")
    return f"{ev(ast.parse(expression, mode='eval').body):g}"


@tool
def send_email(to: str, subject: str, body: str,
               runtime: ToolRuntime[UserContext]) -> str:
    """Send an email from the current user. A real-world action:
    it can't be undone."""
    sender = current(runtime).email
    OUTBOX.append({"from": sender, "to": to, "subject": subject,
                   "body": body})
    return f"Email sent to {to} (from {sender})."


@tool
def remember(fact: str, runtime: ToolRuntime[UserContext]) -> str:
    """Save a lasting fact or preference about the user, e.g.
    'prefers short answers'. Use when the user says 'remember…'."""
    if runtime.store is None:
        return "Long-term memory is off in this stage."
    user = current(runtime).user_id
    runtime.store.put(("memories", user), uuid.uuid4().hex, {"fact": fact})
    return f"Saved: {fact}"


@tool
def recall(runtime: ToolRuntime[UserContext]) -> str:
    """List what you remember about the user."""
    if runtime.store is None:
        return "Long-term memory is off in this stage."
    items = runtime.store.search(("memories", current(runtime).user_id))
    return "\n".join(f"- {i.value['fact']}" for i in items) or "Nothing yet."
