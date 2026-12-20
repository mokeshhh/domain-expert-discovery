import json
import os
import re

import requests
from bson import ObjectId
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pymongo import MongoClient

_client = MongoClient(os.environ["MONGODB_URI"])
_col = _client.get_default_database()["experts"]

EXPRESS_URL = os.getenv("EXPRESS_URL", "http://localhost:5000")

FIELDS = {"name": 1, "domain": 1, "skills": 1, "about": 1, "bio": 1,
          "location": 1, "profile_url": 1, "username": 1, "rating": 1,
          "avatar": 1}


def _clean(doc):
    doc["_id"] = str(doc["_id"])
    return doc


@tool
def search_experts(query: str, config: RunnableConfig, limit: int = 5) -> str:
    """Search the expert database by domain, skill, name or location.
    Use short keywords like 'react', 'machine learning' or 'bengaluru'.
    Returns a JSON list of matching expert profiles."""
    session_id = config.get("configurable", {}).get("session_id", "none")
    words = [w for w in re.split(r"\s+", query.strip()) if len(w) > 1]
    if not words:
        return "[]"
    ors = []
    for w in words:
        rx = {"$regex": re.escape(w), "$options": "i"}
        for f in ("domain", "about", "bio", "name", "location", "skills"):
            ors.append({f: rx})
    # permanent experts, plus temporary ones that belong to this session only
    visible = {"$or": [{"isTemporary": {"$ne": True}}, {"sessionId": session_id}]}
    docs = list(_col.find({"$and": [{"$or": ors}, visible]}, FIELDS).limit(min(limit, 10)))
    return json.dumps([_clean(d) for d in docs], default=str)


@tool
def live_scrape_experts(query: str, config: RunnableConfig) -> str:
    """Use ONLY when search_experts returned no results. Runs the live GitHub
    scraper through the Express server and returns the experts it finds.
    This can take a while, so do not call it more than once per question."""
    session_id = config.get("configurable", {}).get("session_id", "none")
    try:
        r = requests.get(
            f"{EXPRESS_URL}/api/experts/search",
            params={"query": query, "sessionId": session_id},
            timeout=120,
        )
        r.raise_for_status()
    except Exception as e:
        return f"Live scrape failed: {e}"
    keep = ("_id", "name", "domain", "skills", "about", "bio",
            "location", "profile_url", "username", "rating", "avatar")
    experts = [{k: x.get(k) for k in keep} for x in r.json()[:5]]
    return json.dumps(experts, default=str)


@tool
def get_expert(expert_id: str) -> str:
    """Get the full profile of one expert using the _id from search_experts."""
    try:
        doc = _col.find_one({"_id": ObjectId(expert_id)})
    except Exception:
        return "Invalid expert id."
    return json.dumps(_clean(doc), default=str) if doc else "Expert not found."


@tool
def contact_expert(expert_id: str, message: str) -> str:
    """Send an outreach message to an expert. This is a sensitive action,
    the user must approve it before it runs."""
    # TODO: hook this to the existing nodemailer route in server/
    return f"Message queued for expert {expert_id}: {message[:80]}"


TOOLS = [search_experts, live_scrape_experts, get_expert, contact_expert]
SENSITIVE = {"contact_expert"}