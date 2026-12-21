"""'Am I eligible?' matcher. Pure function: the site/API can call it with a student profile.

profile keys (all optional): nationality (ISO2), age, highest_degree (high_school|bachelor|master|phd),
gpa_percent (0-100), experience_years, gender (female|male), target_level (bachelor|master|phd).

Verdicts: not_eligible (a stated rule fails), maybe (a rule could not be evaluated),
eligible (every stated rule passes). Rules the funder did not state are never held against the student.
"""
from __future__ import annotations

from models import LEVEL_AR

RANK = {"high_school": 0, "bachelor": 1, "master": 2, "phd": 3}
LABEL = {"nationality": "الجنسية", "age": "العمر", "degree": "المؤهل", "gpa": "المعدل",
         "experience": "الخبرة", "gender": "الجنس", "level": "المستوى المطلوب"}


def _r(criterion: str, status: str, note: str) -> dict:
    return {"criterion": criterion, "label": LABEL[criterion], "status": status, "note": note}


def check(profile: dict, e: dict, levels: list[str] | None = None) -> dict:
    """Statuses: pass | fail | unknown (needs more info or a group rule)."""
    out = []
    nat = e.get("nationality") or {}
    mode, countries, pn = nat.get("mode", "unknown"), nat.get("countries") or [], profile.get("nationality")
    if mode == "any":
        out.append(_r("nationality", "pass", "مفتوحة لجميع الجنسيات"))
    elif mode in ("include", "exclude") and countries:
        if not pn:
            out.append(_r("nationality", "unknown", "أدخل جنسيتك للتحقق"))
        else:
            ok = (pn in countries) == (mode == "include")
            out.append(_r("nationality", "pass" if ok else "fail",
                          "جنسيتك ضمن الدول المؤهلة" if ok else "جنسيتك غير مشمولة بالمنحة"))
    else:
        out.append(_r("nationality", "unknown", nat.get("group_ar") or "لم تُحدَّد الجنسيات بقائمة، راجع الموقع الرسمي"))

    age = profile.get("age")
    if e.get("age_max") is not None or e.get("age_min") is not None:
        lo, hi = e.get("age_min"), e.get("age_max")
        if age is None:
            out.append(_r("age", "unknown", "أدخل عمرك للتحقق"))
        else:
            ok = (lo is None or age >= lo) and (hi is None or age <= hi)
            rng = f"{lo or '-'} إلى {hi or '-'}"
            out.append(_r("age", "pass" if ok else "fail", f"العمر المطلوب: {rng}"))

    if e.get("required_degree"):
        deg = profile.get("highest_degree")
        if deg is None:
            out.append(_r("degree", "unknown", "أدخل مؤهلك للتحقق"))
        else:
            ok = RANK.get(deg, -1) >= RANK[e["required_degree"]]
            out.append(_r("degree", "pass" if ok else "fail", "المؤهل المطلوب: " + {
                "high_school": "الثانوية", "bachelor": "البكالوريوس", "master": "الماجستير"}[e["required_degree"]]))

    if e.get("min_gpa_value") and e.get("min_gpa_scale"):
        need = e["min_gpa_value"] / e["min_gpa_scale"] * 100
        g = profile.get("gpa_percent")
        if g is None:
            out.append(_r("gpa", "unknown", f"الحد الأدنى نحو {need:.0f}% — أدخل معدلك"))
        else:
            out.append(_r("gpa", "pass" if g >= need else "fail", f"الحد الأدنى نحو {need:.0f}%"))

    if e.get("min_experience_years"):
        x = profile.get("experience_years")
        if x is None:
            out.append(_r("experience", "unknown", "أدخل سنوات خبرتك للتحقق"))
        else:
            out.append(_r("experience", "pass" if x >= e["min_experience_years"] else "fail",
                          f"الخبرة المطلوبة: {e['min_experience_years']:g} سنة على الأقل"))

    if e.get("gender") in ("women_only", "men_only"):
        g = profile.get("gender")
        want = "female" if e["gender"] == "women_only" else "male"
        txt = "للنساء فقط" if want == "female" else "للرجال فقط"
        out.append(_r("gender", "unknown", "أدخل جنسك للتحقق") if g is None
                   else _r("gender", "pass" if g == want else "fail", txt))

    if levels and profile.get("target_level"):
        want = LEVEL_AR.get(profile["target_level"], profile["target_level"])
        ok = want in [LEVEL_AR.get(x, x) for x in levels]
        out.append(_r("level", "pass" if ok else "fail", "المستويات المتاحة في المنحة لا تشمل مستواك" if not ok
                      else "المستوى متاح"))

    statuses = {x["status"] for x in out}
    verdict = "not_eligible" if "fail" in statuses else "maybe" if "unknown" in statuses else "eligible"
    return {"verdict": verdict, "results": out}
