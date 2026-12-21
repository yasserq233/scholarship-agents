import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eligibility_check import check  # noqa: E402
from models import Candidate, EligibilityStruct  # noqa: E402
from storage import Store  # noqa: E402

TODAY = date(2026, 12, 20)


def store(tmp_path):
    s = Store(tmp_path / "data", tmp_path / "site")
    s.upsert(Candidate(name="Test Scholarship", organization="DAAD", country="Germany", kind="gov",
                       levels=["master"], official_url="https://www.daad.de/x", confidence=0.9,
                       deadline="2027-02-01"), TODAY)
    return s, next(iter(s.items))


def struct(**over):
    e = {"nationality": {"mode": "include", "countries": ["eg", "PS", "x", "SDN"]},
         "required_degree": "bachelor", "age_max": 35, "min_gpa_value": 3.0, "min_gpa_scale": 4.0,
         "min_experience_years": 2, "target_tags": ["developing_countries", "made_up"],
         "sources": ["https://www.daad.de/x"], "confidence": 0.9}
    e.update(over)
    return EligibilityStruct(**e).model_dump(mode="json")


def test_model_cleans_noise():
    e = struct()
    assert e["nationality"]["countries"] == ["EG", "PS"]   # lower-case fixed, junk dropped
    assert e["target_tags"] == ["developing_countries"]    # unknown tag dropped
    bad = EligibilityStruct(nationality={"mode": "everyone"}, required_degree="phd", gender="x")
    assert bad.nationality.mode == "unknown" and bad.required_degree is None and bad.gender == "unknown"
    assert EligibilityStruct(conflicts_with_details=None, nationality=None).conflicts_with_details == []


def test_classification_and_missing(tmp_path):
    s, rid = store(tmp_path)
    assert s.set_eligibility(rid, struct()) == "complete"
    assert s.set_eligibility(rid, struct(nationality={"mode": "unknown"})) == "partial"
    assert "nationality" in s.items[rid]["eligibility_struct"]["missing_fields"]
    assert s.set_eligibility(rid, struct(nationality={"mode": "include"})) == "partial"
    assert s.set_eligibility(rid, struct(sources=["https://blog.example.com/p"])) == "needs_review"
    assert s.set_eligibility(rid, struct(confidence=0.4)) == "partial"


def test_conflicts_go_to_review_queue(tmp_path):
    s, rid = store(tmp_path)
    s.set_eligibility(rid, struct(conflicts_with_details=[
        {"field": "age", "details_value": "40", "official_value": "35", "note_ar": "x"}]))
    assert s.items[rid]["eligibility_flags"] == ["conflict:age"]
    assert any("eligibility_conflict:age" in x for q in s.review_queue() for x in q["reasons"])


def test_pending_selection(tmp_path):
    s, rid = store(tmp_path)
    assert len(s.pending_eligibility(5, 30)) == 1
    s.set_eligibility(rid, struct())
    assert s.pending_eligibility(5, 30) == []
    assert len(s.pending_eligibility(5, 30, now=datetime.now(timezone.utc) + timedelta(days=31))) == 1
    s.items[rid]["details_checked_at"] = "2999-01-01T00:00:00+00:00"   # details refreshed later
    assert len(s.pending_eligibility(5, 30)) == 1
    s.mark_eligibility_failed(rid, "x"); s.mark_eligibility_failed(rid, "x"); s.mark_eligibility_failed(rid, "x")
    assert s.pending_eligibility(5, 30) == []


def test_export_exposes_eligibility_and_tags(tmp_path):
    s, rid = store(tmp_path)
    s.set_eligibility(rid, struct())
    s.export_site()
    it = json.loads((tmp_path / "site" / "scholarships.json").read_text(encoding="utf-8"))["items"][0]
    assert it["eligibility"]["age_max"] == 35
    assert it["target_tags"] == [{"id": "developing_countries", "ar": "دول نامية"}]
    s.set_eligibility(rid, struct(sources=["https://blog.example.com/p"]))
    s.export_site()
    it = json.loads((tmp_path / "site" / "scholarships.json").read_text(encoding="utf-8"))["items"][0]
    assert it["eligibility"] is None and it["target_tags"] == []


def test_matcher_verdicts():
    e = struct()
    ok = {"nationality": "PS", "age": 28, "highest_degree": "bachelor", "gpa_percent": 85, "experience_years": 3}
    assert check(ok, e)["verdict"] == "eligible"
    assert check({**ok, "nationality": "US"}, e)["verdict"] == "not_eligible"
    assert check({**ok, "age": 40}, e)["verdict"] == "not_eligible"
    assert check({**ok, "gpa_percent": 70}, e)["verdict"] == "not_eligible"   # needs 75%
    assert check({**ok, "highest_degree": "high_school"}, e)["verdict"] == "not_eligible"
    missing_age = {k: v for k, v in ok.items() if k != "age"}
    assert check(missing_age, e)["verdict"] == "maybe"


def test_matcher_group_unknown_and_unstated_rules():
    group = struct(nationality={"mode": "group", "group_ar": "دول نامية"}, age_max=None, min_gpa_value=None,
                   min_experience_years=None, required_degree=None)
    r = check({"nationality": "EG"}, group)
    assert r["verdict"] == "maybe" and r["results"][0]["note"] == "دول نامية"
    assert check({}, struct(nationality={"mode": "any"}, age_max=None, min_gpa_value=None,
                            min_experience_years=None, required_degree=None))["verdict"] == "eligible"


def test_matcher_gender_and_level():
    e = struct(nationality={"mode": "any"}, gender="women_only", age_max=None, min_gpa_value=None,
               min_experience_years=None, required_degree=None)
    assert check({"gender": "male"}, e)["verdict"] == "not_eligible"
    assert check({"gender": "female", "target_level": "phd"}, e, levels=["master"])["verdict"] == "not_eligible"
    assert check({"gender": "female", "target_level": "master"}, e, levels=["master"])["verdict"] == "eligible"
