from typing import Literal

from pydantic import BaseModel, Field, field_validator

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
