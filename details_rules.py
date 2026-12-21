"""Pure rules for judging a Details Agent result. No network, easy to test."""
from __future__ import annotations

from storage import host, is_official

# Without these the details are shown as "partial" (the site says what is missing).
COMPLETE_BLOCKERS = {"application.how", "eligibility", "documents", "language", "language.accepted_tests"}


def compute_missing(d: dict) -> list[str]:
    m: list[str] = []
    app = d.get("application") or {}
    if not (app.get("method_ar") or app.get("portal_url") or app.get("steps_ar")):
        m.append("application.how")
    el = d.get("eligibility") or {}
    if not any(el.get(k) for k in ("nationalities_ar", "age_ar", "gpa_ar", "experience_ar", "other_ar")):
        m.append("eligibility")
    if not d.get("documents"):
        m.append("documents")
    lang = d.get("language") or {}
    tests = lang.get("accepted_tests") or []
    if lang.get("required") is None and not tests:
        m.append("language")
    elif lang.get("required") and not tests:
        m.append("language.accepted_tests")
    elif tests and not any(t.get("min_overall") for t in tests):
        m.append("language.min_scores")
    if not (d.get("funding") or {}).get("covers_ar"):
        m.append("funding.covers")
    if not d.get("duration_ar"):
        m.append("duration")
    if not d.get("fields_ar"):
        m.append("fields")
    return m


def classify_details(rec: dict, d: dict) -> str:
    """complete | partial | needs_review (sources are not official)."""
    srcs = d.get("sources") or []
    own = host(rec["official_url"])
    if not any(host(u) == own or is_official(u) for u in srcs):
        return "needs_review"
    if d.get("confidence", 0) >= 0.7 and not (COMPLETE_BLOCKERS & set(d.get("missing_fields", []))):
        return "complete"
    return "partial"


def date_flags(rec: dict, d: dict) -> list[str]:
    """The Discovery Agent owns the dates; if the details page disagrees, flag it for review."""
    app = d.get("application") or {}
    flags = []
    for k in ("opens_at", "deadline"):
        a, b = app.get(k), rec.get(k)
        if a and b and a != b:
            flags.append(f"{k}_differs:{b}->{a}")
    return flags
