import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery import extract_json_array  # noqa: E402
from models import Candidate  # noqa: E402
from storage import Store, compute_status, is_official  # noqa: E402

TODAY = date(2026, 12, 20)


def cand(**kw):
    base = dict(name="Test Scholarship", organization="Ministry", country="Germany", kind="gov",
                levels=["Masters"], funding="full", official_url="https://www.daad.de/x",
                confidence=0.9, deadline="2027-02-01")
    base.update(kw)
    return Candidate(**base)


def make_store(tmp_path):
    return Store(tmp_path / "data", tmp_path / "site")


def test_status_rules():
    assert compute_status(None, date(2026, 12, 1), False, TODAY) == "closed"
    assert compute_status(date(2027, 1, 10), date(2027, 3, 1), False, TODAY) == "upcoming"
    assert compute_status(date(2026, 12, 1), date(2027, 3, 1), False, TODAY) == "open"
    assert compute_status(None, None, True, TODAY) == "open"
    assert compute_status(None, None, False, TODAY) == "unknown"


def test_official_detection():
    assert is_official("https://www.ox.ac.uk/a")
    assert is_official("https://studyinjapan.go.jp/a")
    assert is_official("https://csc.edu.cn")
    assert not is_official("https://scholarship-blog.com/post")
    assert not is_official("https://abc.go.com/x")


def test_open_scholarship_is_published(tmp_path):
    s = make_store(tmp_path)
    assert s.upsert(cand(), TODAY) == "new"
    assert s.export_site() == 1


def test_announced_opening_date_is_kept_then_opens_then_closes(tmp_path):
    s = make_store(tmp_path)
    s.upsert(cand(opens_at="2027-01-10", deadline="2027-03-01"), TODAY)
    r = next(iter(s.items.values()))
    assert r["status"] == "upcoming" and r["published"] and r["opens_at"] == "2027-01-10"
    assert s.refresh_statuses(date(2027, 1, 10))["opened"] == 1
    assert r["status"] == "open"
    assert s.refresh_statuses(date(2027, 3, 2))["closed"] == 1
    assert r["status"] == "closed" and not r["published"]
    assert s.export_site() == 0


def test_dedupe_and_date_change_history(tmp_path):
    s = make_store(tmp_path)
    s.upsert(cand(name="Test Scholarship"), TODAY)
    assert s.upsert(cand(name="test  scholarship!", deadline="2027-02-15"), TODAY) == "updated"
    assert len(s.items) == 1
    assert next(iter(s.items.values()))["history"][0]["field"] == "deadline"


def test_null_date_does_not_erase_known_date(tmp_path):
    s = make_store(tmp_path)
    s.upsert(cand(), TODAY)
    s.upsert(cand(deadline=None), TODAY)
    assert next(iter(s.items.values()))["deadline"] == "2027-02-01"


def test_unofficial_or_low_confidence_goes_to_review(tmp_path):
    s = make_store(tmp_path)
    s.upsert(cand(name="Blog Scholarship", official_url="https://some-blog.com/p"), TODAY)
    s.upsert(cand(name="Shaky Scholarship", confidence=0.4), TODAY)
    s.upsert(cand(name="No Dates Scholarship", deadline=None), TODAY)
    assert s.export_site() == 0
    assert len(s.review_queue()) == 3


def test_closed_new_item_is_skipped(tmp_path):
    s = make_store(tmp_path)
    assert s.upsert(cand(deadline="2026-11-01"), TODAY) == "skipped"


def test_extract_json_array_handles_fences_and_noise():
    assert extract_json_array('text ```json\n[{"a": 1}]\n``` end') == [{"a": 1}]
    assert extract_json_array("no data here") == []
    assert extract_json_array("[]") == []
