"""JSON-file storage. The same interface can later be backed by Postgres/Supabase."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import config
from models import LEVEL_AR, Candidate

LIVE = ("open", "upcoming")
_ACADEMIC_GOV = re.compile(r"\.(ac|edu|gov|go|gouv|gob|gv)\.[a-z]{2}$")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", s.lower())


def make_id(name: str, country: str) -> str:
    return hashlib.sha1(f"{slug(name)}|{slug(country)}".encode()).hexdigest()[:12]


def host(url: str) -> str:
    h = urlparse(url).netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


def is_official(url: str) -> bool:
    h = host(url)
    if not h or "." not in h:
        return False
    if any(h == a or h.endswith("." + a) for a in config.OFFICIAL_ALLOWLIST):
        return True
    dotted = "." + h
    return dotted.endswith(config.OFFICIAL_SUFFIXES) or bool(_ACADEMIC_GOV.search(dotted))


def compute_status(opens_at: date | None, deadline: date | None, rolling: bool, today: date) -> str:
    """closed | upcoming | open | unknown.

    upcoming = opening date announced and still in the future.
    open     = already open and (deadline known and in the future, or rolling).
    unknown  = not enough date information to publish; goes to the review queue.
    """
    if deadline and deadline < today:
        return "closed"
    if opens_at and opens_at > today:
        return "upcoming"
    if deadline or rolling:
        return "open"
    return "unknown"


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class Store:
    def __init__(self, data_dir: Path | None = None, site_dir: Path | None = None):
        self.data_dir = Path(data_dir or config.DATA_DIR)
        self.site_dir = Path(site_dir or config.SITE_DIR)
        self.path = self.data_dir / "scholarships.json"
        self.items: dict[str, dict] = {}
        if self.path.exists():
            self.items = {r["id"]: r for r in json.loads(self.path.read_text(encoding="utf-8"))}

    # ---- writes -----------------------------------------------------------
    def upsert(self, c: Candidate, today: date) -> str:
        """Returns new | updated | seen | skipped."""
        now = _now()
        rid = make_id(c.name, c.country)
        old = self.items.get(rid)
        status = compute_status(c.opens_at, c.deadline, c.rolling, today)

        if old is None:
            if status == "closed":
                return "skipped"
            rec = {
                "id": rid, "name": c.name, "name_ar": c.name_ar, "organization": c.organization,
                "country": c.country, "kind": c.kind, "levels": c.levels, "funding": c.funding,
                "opens_at": c.opens_at.isoformat() if c.opens_at else None,
                "deadline": c.deadline.isoformat() if c.deadline else None,
                "rolling": c.rolling, "official_url": c.official_url,
                "source_urls": sorted(set(c.source_urls)), "evidence": c.evidence,
                "confidence": c.confidence, "status": status, "published": False,
                "first_seen": now, "last_seen": now, "history": [],
            }
            self._reclassify(rec, today)
            self.items[rid] = rec
            return "new"

        changes = []
        for field, val in (("opens_at", c.opens_at), ("deadline", c.deadline)):
            v = val.isoformat() if val else None
            if v and old[field] != v:  # a null never erases a known date
                changes.append({"at": now, "field": field, "from": old[field], "to": v})
                old[field] = v
        old["rolling"] = old["rolling"] or c.rolling
        old["source_urls"] = sorted(set(old["source_urls"]) | set(c.source_urls))
        old["confidence"] = max(old["confidence"], c.confidence)
        old["last_seen"] = now
        old["history"].extend(changes)
        self._reclassify(old, today)
        return "updated" if changes else "seen"

    def _reclassify(self, r: dict, today: date) -> None:
        r["status"] = compute_status(_d(r["opens_at"]), _d(r["deadline"]), r["rolling"], today)
        r["published"] = (
            r["status"] in LIVE
            and r["confidence"] >= config.MIN_CONFIDENCE
            and is_official(r["official_url"])
            and not r.get("blocked", False)  # set blocked=true by hand to hide an item for good
        )

    def refresh_statuses(self, today: date) -> dict:
        """upcoming -> open when the opening date arrives, open -> closed after the deadline."""
        moved = {"opened": 0, "closed": 0}
        for r in self.items.values():
            before = r["status"]
            self._reclassify(r, today)
            if before == "upcoming" and r["status"] == "open":
                moved["opened"] += 1
            if before in LIVE and r["status"] == "closed":
                moved["closed"] += 1
        return moved

    # ---- details (written by the Details Agent) ---------------------------
    def pending_details(self, limit: int, ttl_days: int, now: datetime | None = None) -> list[dict]:
        """Live scholarships that still need details, or whose details are stale/outdated."""
        now = now or datetime.now(timezone.utc)

        def age_days(iso: str) -> int:
            return (now - datetime.fromisoformat(iso)).days

        def need(r: dict) -> bool:
            if r.get("blocked") or r["status"] not in LIVE:
                return False
            if r.get("details_attempts", 0) >= 3:  # keep failing: wait a full TTL before retrying
                la = r.get("details_last_attempt")
                return bool(la) and age_days(la) >= ttl_days
            chk = r.get("details_checked_at")
            if not chk or "details" not in r:
                return True
            if age_days(chk) >= ttl_days:
                return True
            return any(h["at"] > chk for h in r["history"])  # dates changed since last check

        todo = [r for r in self.items.values() if need(r)]
        todo.sort(key=lambda r: (not r["published"],
                                 (r["deadline"] if r["status"] == "open" else r["opens_at"]) or "9999-12-31"))
        return todo[:limit]

    def set_details(self, rid: str, d: dict, now: str | None = None) -> str:
        from details_rules import classify_details, compute_missing, date_flags

        r = self.items[rid]
        d["missing_fields"] = sorted(set(d.get("missing_fields", [])) | set(compute_missing(d)))
        r["details"] = d
        r["details_status"] = classify_details(r, d)
        r["details_flags"] = date_flags(r, d)
        r["details_checked_at"] = now or _now()
        r["details_attempts"] = 0
        r.pop("details_error", None)
        return r["details_status"]

    def mark_details_failed(self, rid: str, error: str) -> None:
        r = self.items[rid]
        r["details_attempts"] = r.get("details_attempts", 0) + 1
        r["details_last_attempt"] = _now()
        r["details_error"] = error[:300]

    # ---- eligibility (written by the Eligibility Agent) --------------------
    def pending_eligibility(self, limit: int, ttl_days: int, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now(timezone.utc)

        def age_days(iso: str) -> int:
            return (now - datetime.fromisoformat(iso)).days

        def need(r: dict) -> bool:
            if r.get("blocked") or r["status"] not in LIVE:
                return False
            if r.get("eligibility_attempts", 0) >= 3:
                la = r.get("eligibility_last_attempt")
                return bool(la) and age_days(la) >= ttl_days
            chk = r.get("eligibility_checked_at")
            if not chk or "eligibility_struct" not in r:
                return True
            if age_days(chk) >= ttl_days:
                return True
            if (r.get("details_checked_at") or "") > chk:  # details were refreshed: cross-check again
                return True
            return any(h["at"] > chk for h in r["history"])

        todo = [r for r in self.items.values() if need(r)]
        todo.sort(key=lambda r: (not r["published"],
                                 (r["deadline"] if r["status"] == "open" else r["opens_at"]) or "9999-12-31"))
        return todo[:limit]

    def set_eligibility(self, rid: str, e: dict, now: str | None = None) -> str:
        from eligibility_rules import classify, compute_missing, conflict_flags

        r = self.items[rid]
        e["missing_fields"] = sorted(set(e.get("missing_fields", [])) | set(compute_missing(e)))
        r["eligibility_struct"] = e
        r["eligibility_status"] = classify(r, e)
        r["eligibility_flags"] = conflict_flags(e)
        r["eligibility_checked_at"] = now or _now()
        r["eligibility_attempts"] = 0
        r.pop("eligibility_error", None)
        return r["eligibility_status"]

    def mark_eligibility_failed(self, rid: str, error: str) -> None:
        r = self.items[rid]
        r["eligibility_attempts"] = r.get("eligibility_attempts", 0) + 1
        r["eligibility_last_attempt"] = _now()
        r["eligibility_error"] = error[:300]

    # ---- outputs ----------------------------------------------------------
    def save(self) -> None:
        _write(self.path, sorted(self.items.values(), key=lambda r: r["id"]))
        _write(self.data_dir / "review_queue.json", self.review_queue())

    def review_queue(self) -> list[dict]:
        out = []
        for r in self.items.values():
            if r["status"] == "closed" or r.get("blocked"):
                continue
            reasons = []
            if not r["published"]:
                if r["status"] == "unknown":
                    reasons.append("no_deadline_or_open_date")
                if r["confidence"] < config.MIN_CONFIDENCE:
                    reasons.append("low_confidence")
                if not is_official(r["official_url"]):
                    reasons.append("url_not_recognised_as_official")
            if r.get("details_status") == "needs_review":
                reasons.append("details_sources_not_official")
            reasons += [f"details_{f}" for f in r.get("details_flags", [])]
            if r.get("eligibility_status") == "needs_review":
                reasons.append("eligibility_sources_not_official")
            reasons += [f"eligibility_{f}" for f in r.get("eligibility_flags", [])]
            if reasons:
                out.append({"id": r["id"], "name": r["name"], "url": r["official_url"], "reasons": reasons})
        return out

    def export_site(self) -> int:
        from eligibility_rules import tags_ar

        live = [
            r for r in self.items.values()
            if r["published"] and (config.SHOW_UPCOMING or r["status"] == "open")
        ]
        live.sort(key=lambda r: (
            r["status"] != "open",
            (r["deadline"] if r["status"] == "open" else r["opens_at"]) or "9999-12-31",
        ))
        items = [{
            "id": r["id"], "name": r["name"], "name_ar": r["name_ar"],
            "organization": r["organization"], "country": r["country"], "kind": r["kind"],
            "levels": [LEVEL_AR[x] for x in r["levels"]], "funding": r["funding"],
            "status": r["status"], "opens_at": r["opens_at"], "deadline": r["deadline"],
            "rolling": r["rolling"], "official_url": r["official_url"],
            "confidence": r["confidence"], "last_seen": r["last_seen"],
            "details_status": r.get("details_status"),
            "details_checked_at": r.get("details_checked_at"),
            "details": r["details"] if r.get("details_status") in ("complete", "partial") else None,
            "eligibility": r["eligibility_struct"] if r.get("eligibility_status") in ("complete", "partial") else None,
            "eligibility_status": r.get("eligibility_status"),
            "target_tags": tags_ar(r["eligibility_struct"]) if r.get("eligibility_status") in ("complete", "partial") else [],
        } for r in live]
        _write(self.site_dir / "scholarships.json",
               {"generated_at": _now(), "count": len(items), "items": items})
        return len(items)
