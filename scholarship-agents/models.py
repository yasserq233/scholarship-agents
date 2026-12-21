from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

LEVEL_AR = {"bachelor": "بكالوريوس", "master": "ماجستير", "phd": "دكتوراه"}
LEVEL_ALIASES = {
    "bachelor": "bachelor", "bachelors": "bachelor", "undergraduate": "bachelor",
    "master": "master", "masters": "master", "msc": "master", "postgraduate": "master",
    "phd": "phd", "doctorate": "phd", "doctoral": "phd",
}


class Candidate(BaseModel):
    """One scholarship as reported by the Discovery Agent (before storage)."""

    name: str = Field(min_length=3)
    name_ar: str | None = None
    organization: str
    country: str
    kind: Literal["gov", "uni", "other"] = "other"
    levels: list[str] = Field(default_factory=list)
    funding: Literal["full", "partial", "unknown"] = "unknown"
    opens_at: date | None = None
    deadline: date | None = None
    rolling: bool = False
    official_url: str
    source_urls: list[str] = Field(default_factory=list)
    evidence: str = ""
    confidence: float = 0.0

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, v):
        return v if v in ("gov", "uni", "other") else "other"

    @field_validator("funding", mode="before")
    @classmethod
    def _funding(cls, v):
        return v if v in ("full", "partial", "unknown") else "unknown"

    @field_validator("levels", mode="before")
    @classmethod
    def _levels(cls, v):
        out = []
        for x in v or []:
            k = LEVEL_ALIASES.get(str(x).strip().lower())
            if k and k not in out:
                out.append(k)
        return out

    @field_validator("confidence")
    @classmethod
    def _conf(cls, v):
        return max(0.0, min(1.0, v))

    @field_validator("official_url")
    @classmethod
    def _url(cls, v):
        if not str(v).startswith(("http://", "https://")):
            raise ValueError("official_url must be an http(s) URL")
        return v


# ---------------------------------------------------------------------------
# Details Agent output. Text values are Arabic summaries (paraphrased), while
# names of tests, scores, dates and amounts are kept exactly as the source states.
# ---------------------------------------------------------------------------
class Lenient(BaseModel):
    """Ignores null values so that defaults apply (models often emit null for lists)."""

    @model_validator(mode="before")
    @classmethod
    def _drop_nulls(cls, data):
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if v is not None}
        return data


class LangTest(Lenient):
    name: str
    min_overall: str | None = None
    min_per_band: str | None = None
    notes_ar: str | None = None


class Language(Lenient):
    required: bool | None = None
    accepted_tests: list[LangTest] = Field(default_factory=list)
    validity_ar: str | None = None
    exemptions_ar: list[str] = Field(default_factory=list)
    timing_ar: str | None = None
    notes_ar: str | None = None


class Funding(Lenient):
    covers_ar: list[str] = Field(default_factory=list)
    stipend_ar: str | None = None
    notes_ar: str | None = None


class Application(Lenient):
    method_ar: str | None = None
    portal_url: str | None = None
    steps_ar: list[str] = Field(default_factory=list)
    opens_at: date | None = None
    deadline: date | None = None
    selection_ar: str | None = None
    results_ar: str | None = None
    fee_ar: str | None = None


class Eligibility(Lenient):
    nationalities_ar: str | None = None
    excluded_ar: str | None = None
    age_ar: str | None = None
    gpa_ar: str | None = None
    experience_ar: str | None = None
    other_ar: list[str] = Field(default_factory=list)


class Document(Lenient):
    name_ar: str
    required: bool | None = True
    notes_ar: str | None = None


class Details(Lenient):
    summary_ar: str | None = None
    duration_ar: str | None = None
    fields_ar: list[str] = Field(default_factory=list)
    benefits_ar: list[str] = Field(default_factory=list)
    funding: Funding = Field(default_factory=Funding)
    application: Application = Field(default_factory=Application)
    eligibility: Eligibility = Field(default_factory=Eligibility)
    language: Language = Field(default_factory=Language)
    documents: list[Document] = Field(default_factory=list)
    important_notes_ar: list[str] = Field(default_factory=list)
    target_audience_ar: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    missing_fields: list[str] = Field(default_factory=list)

    @field_validator("confidence")
    @classmethod
    def _conf(cls, v):
        return max(0.0, min(1.0, v))


# ---------------------------------------------------------------------------
# Eligibility Agent output: machine-readable conditions + target audience.
# ---------------------------------------------------------------------------
TARGET_TAGS = {
    "developing_countries": "دول نامية", "women": "النساء", "researchers": "باحثون",
    "future_leaders": "قادة المستقبل", "refugees": "لاجئون", "low_income": "ذوو الدخل المحدود",
    "academic_excellence": "المتفوقون دراسياً", "professionals": "أصحاب الخبرة المهنية",
    "regional": "منطقة محددة", "stem": "العلوم والتقنية", "disabilities": "ذوو الإعاقة",
    "fresh_graduates": "حديثو التخرج", "all_nationalities": "كل الجنسيات",
}
DEGREES = ("high_school", "bachelor", "master")


class NationalityRule(Lenient):
    mode: Literal["any", "include", "exclude", "group", "unknown"] = "unknown"
    countries: list[str] = Field(default_factory=list)  # ISO 3166-1 alpha-2
    group_ar: str | None = None  # e.g. "دول نامية حسب قائمة محددة" when no explicit list
    notes_ar: str | None = None

    @field_validator("mode", mode="before")
    @classmethod
    def _mode(cls, v):
        return v if v in ("any", "include", "exclude", "group", "unknown") else "unknown"

    @field_validator("countries", mode="before")
    @classmethod
    def _countries(cls, v):
        out = []
        for c in v or []:
            c = str(c).strip().upper()
            if len(c) == 2 and c.isalpha() and c not in out:
                out.append(c)
        return out


class Conflict(Lenient):
    field: str
    details_value: str | None = None
    official_value: str | None = None
    note_ar: str | None = None


class EligibilityStruct(Lenient):
    nationality: NationalityRule = Field(default_factory=NationalityRule)
    age_min: int | None = None
    age_max: int | None = None
    required_degree: Literal["high_school", "bachelor", "master"] | None = None
    min_gpa_value: float | None = None
    min_gpa_scale: float | None = None
    min_experience_years: float | None = None
    gender: Literal["any", "women_only", "men_only", "unknown"] = "unknown"
    fields_restricted_ar: list[str] = Field(default_factory=list)  # empty = no restriction stated
    requires_admission_first: bool | None = None
    interview_required: bool | None = None
    no_other_scholarship: bool | None = None
    return_home_obligation: bool | None = None
    target_tags: list[str] = Field(default_factory=list)
    target_audience_ar: list[str] = Field(default_factory=list)
    conflicts_with_details: list[Conflict] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    missing_fields: list[str] = Field(default_factory=list)

    @field_validator("required_degree", mode="before")
    @classmethod
    def _deg(cls, v):
        return v if v in DEGREES else None

    @field_validator("gender", mode="before")
    @classmethod
    def _gender(cls, v):
        return v if v in ("any", "women_only", "men_only") else "unknown"

    @field_validator("target_tags", mode="before")
    @classmethod
    def _tags(cls, v):
        return [t for t in dict.fromkeys(v or []) if t in TARGET_TAGS]

    @field_validator("confidence")
    @classmethod
    def _conf(cls, v):
        return max(0.0, min(1.0, v))
