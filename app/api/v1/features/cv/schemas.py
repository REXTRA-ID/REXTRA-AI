from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class CVEducationIn(BaseModel):
    level: str = Field(min_length=1, max_length=30)
    program: str = Field(default="", max_length=150)
    # None when an older backend does not say; True while still studying.
    ongoing: bool | None = None
    # Graduation month: expected when ongoing, actual otherwise.
    graduation: str = Field(default="", pattern=r"^(\d{4}-(0[1-9]|1[0-2]))?$")


class CVActivityIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    category: str = Field(default="", max_length=60)
    name: str = Field(min_length=1, max_length=200)
    role: str = Field(default="", max_length=150)
    organization: str = Field(default="", max_length=150)
    start: str = Field(pattern=MONTH)
    end: str = Field(default="", pattern=r"^(\d{4}-(0[1-9]|1[0-2]))?$")
    activities: str = Field(default="", max_length=3000)
    outcomes: str = Field(default="", max_length=3000)


class CVDraftRequest(BaseModel):
    language: Literal["id", "en"]
    target_position: str = Field(min_length=1, max_length=150)
    education: list[CVEducationIn] = Field(default_factory=list, max_length=5)
    activities: list[CVActivityIn] = Field(min_length=1, max_length=40)

    @field_validator("target_position")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("target_position is empty")
        return v.strip()

    @field_validator("activities")
    @classmethod
    def _unique_ids(cls, v: list[CVActivityIn]) -> list[CVActivityIn]:
        ids = [a.id for a in v]
        if len(ids) != len(set(ids)):
            raise ValueError("activity ids must be unique")
        return v


class CVDraftItem(BaseModel):
    id: str
    relevant: bool
    bullets: list[str]


class CVQuestion(BaseModel):
    id: str  # an activity id, or "summary"
    question: str


class CVDraftResponse(BaseModel):
    summary: str
    items: list[CVDraftItem]
    questions: list[CVQuestion]
    # Bullets removed because they used a number the user never wrote.
    rejected_bullets: int
    usage: dict


class CVScoreItemIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    section: str = Field(default="", max_length=30)
    title: str = Field(default="", max_length=150)
    name: str = Field(default="", max_length=200)
    organization: str = Field(default="", max_length=150)
    original: str = Field(default="", max_length=6100)
    bullets: list[str] = Field(default_factory=list, max_length=6)


class CVScoreRequest(BaseModel):
    language: Literal["id", "en"]
    target_position: str = Field(min_length=1, max_length=150)
    education: list[CVEducationIn] = Field(default_factory=list, max_length=5)
    summary: str = Field(default="", max_length=1200)
    items: list[CVScoreItemIn] = Field(default_factory=list, max_length=40)

    @model_validator(mode="after")
    def _something_to_review(self) -> "CVScoreRequest":
        if not self.summary.strip() and not any(i.bullets for i in self.items):
            raise ValueError("nothing to review")
        return self


class CVFinding(BaseModel):
    id: str  # an item id, or "summary"
    before: str  # the exact text the finding is about
    issue: str
    suggestion: str  # empty when there is no safe rewrite


class CVScoreResponse(BaseModel):
    findings: list[CVFinding]
    usage: dict


class ActivityReviewRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(default="", max_length=60)
    role: str = Field(default="", max_length=150)
    ongoing: bool = False
    activities: str = Field(default="", max_length=3000)
    outcomes: str = Field(default="", max_length=3000)

    @model_validator(mode="after")
    def _something_to_review(self) -> "ActivityReviewRequest":
        if not self.activities.strip() and not self.outcomes.strip():
            raise ValueError("nothing to review")
        return self


class JobReadRequest(BaseModel):
    # The app allows 8000; masking contact details can make it a little longer.
    text: str = Field(max_length=9000)

    @field_validator("text")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        if len(v.strip()) < 100:
            raise ValueError("text is too short for a job ad")
        return v.strip()


class JobRequirement(BaseModel):
    quote: str  # the ad's own words
    label: str
    kind: str  # skill, tool, education, experience, language, other
    priority: str  # required or preferred
    terms: list[str]  # names a CV may use for a skill or tool


class JobPosition(BaseModel):
    title: str
    requirements: list[JobRequirement]


class JobReadResponse(BaseModel):
    company: str
    language: str  # id, en, or "" when unknown
    positions: list[JobPosition]  # empty when the text is not a job ad
    usage: dict


class TailorRequirement(BaseModel):
    """Something the job asks for that the user's own data shows."""
    label: str = Field(min_length=1, max_length=60)
    terms: list[str] = Field(default_factory=list, max_length=10)
    item_ids: list[str] = Field(default_factory=list, max_length=40)


class CVTailorRequest(BaseModel):
    language: Literal["id", "en"]
    target_position: str = Field(min_length=1, max_length=150)
    education: list[CVEducationIn] = Field(default_factory=list, max_length=5)
    summary: str = Field(default="", max_length=1200)
    skills: list[str] = Field(default_factory=list, max_length=100)
    items: list[CVScoreItemIn] = Field(min_length=1, max_length=40)
    requirements: list[TailorRequirement] = Field(min_length=1, max_length=20)


class CVTailoredBullet(BaseModel):
    id: str
    index: int | None  # the bullet it replaces, None for a new one
    text: str


class CVTailorResponse(BaseModel):
    summary: str  # empty: keep the old one
    relevant: list[str]
    bullets: list[CVTailoredBullet]
    rejected: int  # rewrites refused by the fact checks
    usage: dict
