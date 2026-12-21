"""Agent 1 - Discovery: finds open scholarships and news about scholarships opening."""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date

import anthropic
from pydantic import ValidationError

import config
from models import Candidate
from storage import Store

log = logging.getLogger("discovery")

SYSTEM = """You are the Discovery Agent of an Arabic directory of government and university \
scholarships for international students. Use web search to find REAL scholarships.

Rules:
- Report only scholarships you actually saw on a page in the search results. Never invent \
names, URLs or dates.
- official_url must be a page of the funder itself (ministry, government agency, embassy, \
university or the foundation). Aggregators, blogs and news sites go in source_urls only.
- Dates are ISO YYYY-MM-DD. Use null when a page does not state the exact date (a month \
alone is not enough).
- Skip scholarships whose deadline is before today, and ones only for the funder's own citizens.
- evidence: one short sentence, in your own words, saying where the dates come from.
- confidence 0-1: 0.9+ only when the official page itself states the dates; 0.5 or less \
when you relied on a secondary source.
- Output ONLY a JSON array. No prose, no markdown fences."""

SCHEMA = """Each item:
{"name": str (original name), "name_ar": str (Arabic name), "organization": str, "country": str \
(study destination), "kind": "gov"|"uni"|"other", "levels": ["bachelor"|"master"|"phd"], \
"funding": "full"|"partial"|"unknown", "opens_at": "YYYY-MM-DD"|null, \
"deadline": "YYYY-MM-DD"|null, "rolling": bool, "official_url": str, \
"source_urls": [str], "evidence": str, "confidence": number}"""


def _prompts(today: date, focus: str) -> list[tuple[str, str]]:
    return [
        ("open", f"""Today is {today.isoformat()}. Focus region for this run: {focus}.
Find up to 10 government or university scholarships for international students that are OPEN \
for applications right now (an application can be submitted today). Set opens_at to the date \
applications opened if stated, otherwise null.
{SCHEMA}"""),
        ("news", f"""Today is {today.isoformat()}. Search news and official announcements from the \
last 14 days about scholarship calls for international students (focus region: {focus}, but \
include other regions if the news is significant).
Return scholarships whose application window OPENS IN THE FUTURE with a specific announced \
opening date (put it in opens_at, and the deadline if announced), and scholarships that just \
opened. Do not return an item if no specific opening date is stated and it is not open yet.
Up to 10 items.
{SCHEMA}"""),
    ]


def extract_json_array(text: str) -> list[dict]:
    t = text.replace("```json", "").replace("```", "")
    m = re.search(r"\[\s*(\{|\])", t)
    end = t.rfind("]")
    if not m or end <= m.start():
        return []
    try:
        data = json.loads(t[m.start(): end + 1])
    except json.JSONDecodeError:
        log.warning("model output was not valid JSON")
        return []
    return [d for d in data if isinstance(d, dict)]


def _ask(client: anthropic.Anthropic, prompt: str) -> str:
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": config.MAX_SEARCHES}]
    for _ in range(5):  # a long search turn may pause; resume it
        r = client.messages.create(
            model=config.MODEL, max_tokens=8000, system=SYSTEM, tools=tools, messages=messages,
        )
        if r.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": r.content})
            continue
        return "".join(b.text for b in r.content if b.type == "text")
    return ""


def run_once(store: Store | None = None, client: anthropic.Anthropic | None = None,
             today: date | None = None) -> dict:
    today = today or date.today()
    store = store or Store()
    client = client or anthropic.Anthropic()
    focus = config.FOCUS[int(time.time() // (config.INTERVAL_HOURS * 3600)) % len(config.FOCUS)]
    stats = {"focus": focus, "new": 0, "updated": 0, "seen": 0, "skipped": 0, "invalid": 0}

    for mission, prompt in _prompts(today, focus):
        try:
            items = extract_json_array(_ask(client, prompt))
        except Exception:
            log.exception("mission %s failed", mission)
            continue
        log.info("mission %s returned %d items", mission, len(items))
        for raw in items:
            try:
                cand = Candidate(**raw)
            except (ValidationError, TypeError) as e:
                stats["invalid"] += 1
                log.warning("dropped invalid item %r: %s", raw.get("name"), e)
                continue
            stats[store.upsert(cand, today)] += 1

    stats.update(store.refresh_statuses(today))
    store.save()
    stats["published"] = store.export_site()
    log.info("run finished: %s", stats)
    return stats
