"""A question's RIASEC type comes from its id, never from the client."""
from datetime import datetime, timezone

import pytest

from app.api.v1.features.career_profile.schemas.riasec import RIASECAnswerItem
from app.api.v1.features.career_profile.services.riasec_service import RIASECService
from app.api.v1.features.career_profile.utils.riasec_types import riasec_type_for


@pytest.mark.parametrize("n,expected", [(1, "R"), (12, "R"), (13, "I"), (36, "A"), (37, "S"), (60, "E"), (72, "C")])
def test_riasec_type_for(n, expected):
    assert riasec_type_for(n) == expected


@pytest.mark.parametrize("n", [0, 73, -1])
def test_riasec_type_for_rejects_out_of_range(n):
    with pytest.raises(ValueError):
        riasec_type_for(n)


def test_submit_ignores_client_question_type():
    now = datetime.now(timezone.utc)
    responses = [
        RIASECAnswerItem(
            question_id=qid, question_type="R",
            answer_value=5 if 13 <= qid <= 24 else 1, answered_at=now,
        )
        for qid in range(1, 73)
    ]

    scores = RIASECService.__new__(RIASECService)._calculate_scores(responses)

    assert scores["I"] == 60
    assert scores["R"] == 12


def test_question_type_is_optional():
    item = RIASECAnswerItem(question_id=5, answer_value=3, answered_at=datetime.now(timezone.utc))
    assert item.question_id == 5
