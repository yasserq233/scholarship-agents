import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import date  # noqa: E402

from details import extract_json_object  # noqa: E402
from details_rules import classify_details, compute_missing, date_flags  # noqa: E402
from models import Candidate, Details  # noqa: E402
from storage import Store  # noqa: E402

TODAY = date(2026, 12, 20)


def store(tmp_path):
    s = Store(tmp_path / "data", tmp_path / "site")
    s.upsert(Candidate(name="Test Scholarship", organization="DAAD", country="Germany", kind="gov",
                       levels=["master"], official_url="https://www.daad.de/x", confidence=0.9,
                       deadline="2027-02-01"), TODAY)
    return s, next(iter(s.items))


def good(**over):
    d = {
        "summary_ar": "منحة", "duration_ar": "سنتان", "fields_ar": ["هندسة"], "benefits_ar": ["راتب"],
        "funding": {"covers_ar": ["الرسوم"]},
        "application": {"method_ar": "عبر البوابة", "portal_url": "https://www.daad.de/apply"},
        "eligibility": {"gpa_ar": "جيد جداً"},
        "language": {"required": True, "accepted_tests": [{"name": "IELTS Academic", "min_overall": "6.5"}]},
        "documents": [{"name_ar": "جواز السفر"}],
        "sources": ["https://www.daad.de/x"], "confidence": 0.9, "missing_fields": [],
    }
    d.update(over)
    return Details(**d).model_dump(mode="json")


def test_null_values_are_tolerated():
    d = Details(**{"documents": None, "language": {"accepted_tests": None, "required": None}, "funding": None})
    assert d.documents == [] and d.language.accepted_tests == []


def test_missing_fields_detect_language_gaps():
    assert "language" in compute_missing(good(language={}))
    assert "language.accepted_tests" in compute_missing(good(language={"required": True}))
    t = good(language={"required": True, "accepted_tests": [{"name": "TOEFL iBT"}]})
    assert "language.min_scores" in compute_missing(t)
    assert not [m for m in compute_missing(good()) if m.startswith("language")]
    assert compute_missing(good(language={"required": False})) .count("language") == 0


def test_complete_vs_partial_vs_needs_review(tmp_path):
    s, rid = store(tmp_path)
    assert s.set_details(rid, good()) == "complete"
    assert s.set_details(rid, good(documents=[])) == "partial"
    assert s.set_details(rid, good(confidence=0.5)) == "partial"
    assert s.set_details(rid, good(sources=["https://random-blog.com/p"])) == "needs_review"


def test_date_conflict_is_flagged_not_applied(tmp_path):
    s, rid = store(tmp_path)
    s.set_details(rid, good(application={"method_ar": "x", "deadline": "2027-03-01"}))
    r = s.items[rid]
    assert r["deadline"] == "2027-02-01"  # Discovery Agent keeps ownership of dates
    assert date_flags(r, r["details"]) == ["deadline_differs:2027-02-01->2027-03-01"]
    assert any("details_deadline_differs" in x for q in s.review_queue() for x in q["reasons"])


def test_pending_selection(tmp_path):
    s, rid = store(tmp_path)
    assert [r["id"] for r in s.pending_details(5, 30)] == [rid]       # never researched
    s.set_details(rid, good())
    assert s.pending_details(5, 30) == []                             # fresh
    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert len(s.pending_details(5, 30, now=later)) == 1              # stale
    s.items[rid]["history"].append({"at": "2999-01-01T00:00:00+00:00", "field": "deadline"})
    assert len(s.pending_details(5, 30)) == 1                         # dates changed after check


def test_failed_attempts_back_off(tmp_path):
    s, rid = store(tmp_path)
    for _ in range(3):
        s.mark_details_failed(rid, "boom")
    assert s.pending_details(5, 30) == []
    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert len(s.pending_details(5, 30, now=later)) == 1


def test_export_includes_details_only_when_usable(tmp_path):
    s, rid = store(tmp_path)
    s.set_details(rid, good())
    s.export_site()
    import json
    items = json.loads((tmp_path / "site" / "scholarships.json").read_text(encoding="utf-8"))["items"]
    assert items[0]["details"]["language"]["accepted_tests"][0]["min_overall"] == "6.5"
    s.set_details(rid, good(sources=["https://random-blog.com/p"]))
    s.export_site()
    items = json.loads((tmp_path / "site" / "scholarships.json").read_text(encoding="utf-8"))["items"]
    assert items[0]["details"] is None


def test_extract_json_object():
    assert extract_json_object('x ```json\n{"a": 1}\n``` y') == {"a": 1}
    try:
        extract_json_object("nothing")
        assert False
    except ValueError:
        pass
