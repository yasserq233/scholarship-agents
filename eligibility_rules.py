"""Pure rules for judging an Eligibility Agent result. No network."""
from __future__ import annotations

from models import TARGET_TAGS
from storage import host, is_official

COMPLETE_BLOCKERS = {"nationality", "nationality.countries"}


def compute_missing(e: dict) -> list[str]:
    m = []
    nat = e.get("nationality") or {}
    mode = nat.get("mode", "unknown")
    if mode == "unknown":
        m.append("nationality")
    elif mode in ("include", "exclude") and not nat.get("countries"):
        m.append("nationality.countries")
    if not e.get("required_degree"):
        m.append("education")
    if not (e.get("target_tags") or e.get("target_audience_ar")):
        m.append("target_audience")
    return m


def classify(rec: dict, e: dict) -> str:
    """complete | partial | needs_review (no official source was used)."""
    own = host(rec["official_url"])
    if not any(host(u) == own or is_official(u) for u in e.get("sources") or []):
        return "needs_review"
    if e.get("confidence", 0) >= 0.7 and not (COMPLETE_BLOCKERS & set(e.get("missing_fields", []))):
        return "complete"
    return "partial"


def conflict_flags(e: dict) -> list[str]:
    return [f"conflict:{c['field']}" for c in e.get("conflicts_with_details") or []]


def tags_ar(e: dict) -> list[dict]:
    return [{"id": t, "ar": TARGET_TAGS[t]} for t in e.get("target_tags") or [] if t in TARGET_TAGS]
