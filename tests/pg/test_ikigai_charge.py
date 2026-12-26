"""RIASEC is free; unlocking Ikigai costs 3 tokens, charged once per session."""
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.v1.features.career_profile.services.ikigai_service import IkigaiService
from app.api.v1.features.career_profile.services.session_service import SessionService
from tests.pg.conftest import balance_of, ledger_rows


@pytest.fixture(autouse=True)
def stub_llm(monkeypatch):
    stub = AsyncMock(return_value=[])
    monkeypatch.setattr(IkigaiService, "_generate_ikigai_content", stub)
    return stub


def test_start_recommendation_is_free(db, make_user):
    user = make_user(balance=5)

    SessionService(db).start_session(
        user=user, persona_type="PATHFINDER", test_goal="RECOMMENDATION",
        uses_ikigai=True, target_profession_id=None,
    )

    assert balance_of(db, user) == 5
    assert ledger_rows(db, user) == []


async def test_ikigai_start_charges_once(db, make_user, make_session):
    user = make_user(balance=5)
    session = make_session(user)
    service = IkigaiService(db)

    await service.start_ikigai_session(user=user, session_token=session.session_token)
    await service.start_ikigai_session(user=user, session_token=session.session_token)

    db.refresh(session)
    assert balance_of(db, user) == 2
    rows = ledger_rows(db, user)
    assert [(r.direction, r.amount, r.source_type) for r in rows] == [("OUT", 3, "USAGE")]
    assert session.status == "ikigai_ongoing"
    assert session.ikigai_unlocked_at is not None


async def test_ikigai_start_insufficient_is_402(db, make_user, make_session):
    user = make_user(balance=2)
    session = make_session(user)

    with pytest.raises(HTTPException) as exc:
        await IkigaiService(db).start_ikigai_session(user=user, session_token=session.session_token)

    assert exc.value.status_code == 402
    assert exc.value.detail["error"] == "insufficient_tokens"
    assert exc.value.detail["balance"] == 2
    assert exc.value.detail["required"] == 3
    db.refresh(session)
    assert session.status == "riasec_completed"
    assert session.ikigai_unlocked_at is None


async def test_ikigai_start_without_wallet_is_402(db, make_user, make_session):
    user = make_user(balance=None)
    session = make_session(user)

    with pytest.raises(HTTPException) as exc:
        await IkigaiService(db).start_ikigai_session(user=user, session_token=session.session_token)

    assert exc.value.status_code == 402
    assert exc.value.detail["balance"] == 0


async def test_llm_failure_keeps_payment(db, make_user, make_session, stub_llm):
    user = make_user(balance=5)
    session = make_session(user)
    service = IkigaiService(db)

    stub_llm.side_effect = RuntimeError("LLM down")
    with pytest.raises(RuntimeError):
        await service.start_ikigai_session(user=user, session_token=session.session_token)

    db.refresh(session)
    assert balance_of(db, user) == 2
    assert session.status == "ikigai_ongoing"
    assert session.ikigai_unlocked_at is not None

    stub_llm.side_effect = None
    await service.start_ikigai_session(user=user, session_token=session.session_token)
    assert balance_of(db, user) == 2


async def test_content_and_submit_require_unlock(db, make_user, make_session):
    user = make_user(balance=5)
    session = make_session(user)
    service = IkigaiService(db)

    with pytest.raises(HTTPException) as exc:
        await service.get_ikigai_content(user=user, session_token=session.session_token)
    assert exc.value.status_code == 402
    assert exc.value.detail["error"] == "ikigai_locked"

    with pytest.raises(HTTPException) as exc:
        await service.submit_dimension(
            user=user, session_token=session.session_token,
            dimension_name="what_you_love", selected_profession_ids=[],
            selection_type="not_selected", reasoning_text="x" * 30,
        )
    assert exc.value.status_code == 402
    assert exc.value.detail["error"] == "ikigai_locked"


def test_content_includes_dimension_options():
    from app.api.v1.features.career_profile.schemas.ikigai import CandidateWithContent

    dims = {
        "what_you_love": "a", "what_you_are_good_at": "b",
        "what_the_world_needs": "c", "what_you_can_be_paid_for": "d",
    }
    c = CandidateWithContent(
        profession_id=1, profession_name="X", display_order=1, congruence_score=0.9,
        dimension_content=dims, dimension_options=dims,
    )
    assert c.model_dump()["dimension_options"]["what_you_love"] == "a"


async def test_ikigai_start_without_candidates_is_refused_before_charging(db, make_user, make_session):
    user = make_user(balance=5)
    session = make_session(user, candidates=())

    with pytest.raises(HTTPException) as exc:
        await IkigaiService(db).start_ikigai_session(user=user, session_token=session.session_token)

    assert exc.value.status_code == 409
    assert exc.value.detail["error"] == "no_candidates"
    db.refresh(session)
    assert session.status == "riasec_completed"
    assert balance_of(db, user) == 5
    assert ledger_rows(db, user) == []


async def test_first_answer_saves_and_second_is_rejected(db, make_user, make_session):
    user = make_user(balance=5)
    session = make_session(user)
    service = IkigaiService(db)
    await service.start_ikigai_session(user=user, session_token=session.session_token)

    kwargs = dict(
        user=user, session_token=session.session_token, dimension_name="what_you_love",
        selected_profession_ids=[7], selection_type="selected",
        reasoning_text="Saya suka merancang sistem backend.",
    )
    saved = await service.submit_dimension(**kwargs)
    assert saved.dimension_saved == "what_you_love"
    assert saved.dimensions_completed == ["what_you_love"]

    with pytest.raises(HTTPException) as exc:
        await service.submit_dimension(**kwargs)
    assert exc.value.status_code == 400
