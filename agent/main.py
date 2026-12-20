import json
from pathlib import Path

from dotenv import load_dotenv

# agent/.env first (optional), then reuse the keys already in server/.env
load_dotenv()
load_dotenv(Path(__file__).resolve().parent.parent / "server" / ".env")

from fastapi import FastAPI  # noqa: E402
from langchain_core.messages import HumanMessage, ToolMessage  # noqa: E402
from langgraph.types import Command  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from graph import graph  # noqa: E402

app = FastAPI(title="Expert Discovery Agent")


class ChatIn(BaseModel):
    thread_id: str
    message: str
    session_id: str = "none"


class ResumeIn(BaseModel):
    thread_id: str
    session_id: str = "none"
    type: str = "approve"  # approve | reject


def _package(result, config):
    experts = []
    for m in reversed(result["messages"]):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, ToolMessage) and m.name in ("search_experts", "live_scrape_experts"):
            try:
                experts = json.loads(m.content) + experts
            except Exception:
                pass

    # remove duplicate experts (same _id returned by more than one tool call)
    seen = set()
    unique = []
    for e in experts:
        key = e.get("_id")
        if key in seen:
            continue
        seen.add(key)
        unique.append(e)
    experts = unique

    pending = result.get("__interrupt__")
    out = {"ai": "", "experts": experts, "pending_approval": None}
    if pending:
        out["pending_approval"] = pending[0].value
        out["ai"] = "I need your approval before doing this."
    else:
        out["ai"] = result["messages"][-1].content
    return out


@app.post("/chat")
def chat(body: ChatIn):
    config = {"configurable": {"thread_id": body.thread_id, "session_id": body.session_id}}
    result = graph.invoke({"messages": [HumanMessage(content=body.message)]}, config)
    return _package(result, config)


@app.post("/resume")
def resume(body: ResumeIn):
    config = {"configurable": {"thread_id": body.thread_id, "session_id": body.session_id}}
    result = graph.invoke(Command(resume={"type": body.type}), config)
    return _package(result, config)


@app.get("/health")
def health():
    return {"ok": True}