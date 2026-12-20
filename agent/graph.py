import os

from langchain_core.messages import SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt

from tools import SENSITIVE, TOOLS

SYSTEM = SystemMessage(content=(
    "You are the assistant for the Domain Expert Discovery platform. "
    "Use search_experts whenever the user wants people, skills or domains. "
    "Answer only from tool results, never invent experts. "
    "If search_experts finds nothing, call live_scrape_experts once, then answer from its result. "
    "If that also finds nothing, say so. "
    "The UI already shows every expert as a card, so never list or describe the experts in your reply. "
    "Reply in 1-2 short sentences: say how many you found, whether they came from the database or a live scrape, "
    "and offer to pull a full profile for one of them. "
    "Only call contact_expert when the user clearly asks to contact someone."
))

llm = ChatOpenAI(
    model=os.getenv("LLM_MODEL", "accounts/fireworks/models/deepseek-v4p1-flash-1214"),
    base_url="https://api.fireworks.ai/inference/v1",
    api_key=os.environ["FIREWORKS_API_KEY"],
    temperature=0.2,
).bind_tools(TOOLS)


def agent(state: MessagesState):
    return {"messages": [llm.invoke([SYSTEM] + state["messages"])]}


def route(state: MessagesState):
    last = state["messages"][-1]
    calls = getattr(last, "tool_calls", None)
    if not calls:
        return END
    if any(c["name"] in SENSITIVE for c in calls):
        return "approval"
    return "tools"


def approval(state: MessagesState):
    last = state["messages"][-1]
    call = next(c for c in last.tool_calls if c["name"] in SENSITIVE)
    decision = interrupt({"action": call["name"], "args": call["args"]})
    if decision.get("type") == "approve":
        return Command(goto="tools")
    rejected = [ToolMessage(content="User rejected this action.", tool_call_id=c["id"])
                for c in last.tool_calls]
    return Command(goto="agent", update={"messages": rejected})


builder = StateGraph(MessagesState)
builder.add_node("agent", agent)
builder.add_node("tools", ToolNode(TOOLS))
builder.add_node("approval", approval)
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", route, ["tools", "approval", END])
builder.add_edge("tools", "agent")

graph = builder.compile(checkpointer=MemorySaver())
