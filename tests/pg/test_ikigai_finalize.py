"""Answering the 4th Ikigai dimension scores the candidates and completes the session.

Only the LLM calls and the profession lookup (whose models cannot be
mapped in isolation) are stubbed; every write goes to Postgres.
"""
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.v1.features.career_profile.models.result import CareerRecommendation
from app.api.v1.features.career_profile.models.riasec import RIASECResult
from app.api.v1.features.career_profile.models.user_career_profile import UserCareerProfile
from app.api.v1.features.career_profile.repositories.profession_repo import ProfessionRepository
from app.api.v1.features.career_profile.services import ikigai_service
from app.api.v1.features.career_profile.services.ikigai_service import IkigaiService
from app.api.v1.features.career_profile.services.recommendation_narrative_service import (
    RecommendationNarrativeService,
)
from app.db.models.kenalidiri_history import KenaliDiriHistory

DIMENSIONS = ["what_you_love", "what_you_are_good_at", "what_the_world_needs", "what_you_can_be_paid_for"]


@pytest.fixture(autouse=True)
def stubs(monkeypatch):
    monkeypatch.setattr(IkigaiService, "_generate_ikigai_content", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        ProfessionRepository, "get_profession_contexts_for_scoring",
        lambda self, ids: [{"profession_id": i, "name": f"Profesi {i}", "about_description": "", "activities": []} for i in ids],
    )

    async def score(dimension_name, user_reasoning_text, profession_contexts):
        return [{"profession_id": pc["profession_id"], "r_raw": 0.9 if pc["profession_id"] == 7 else 0.3}
                for pc in profession_contexts]

    monkeypatch.setattr(ikigai_service.career_profile_ai_service, "score_ikigai_batch", score)
    monkeypatch.setattr(
        ProfessionRepository, "get_profession_contexts_for_recommendation", lambda self, ids: {},
    )
    monkeypatch.setattr(
        RecommendationNarrativeService, "generate_recommendations_narrative",
        AsyncMock(return_value={"match_reasoning": {"7": "Cocok karena kamu suka sistem."}}),
    )


async def _answer_all(db, user, session):
    db.add(RIASECResult(
        test_session_id=session.id, score_r=48, score_i=60, score_a=24, score_s=24,
        score_e=24, score_c=36, riasec_code_id=1, riasec_code_type="triple",
    ))
    db.add(KenaliDiriHistory(user_id=user.id, test_category_id=3, detail_session_id=session.id, status="ongoing"))
    db.flush()
    service = IkigaiService(db)
    await service.start_ikigai_session(user=user, session_token=session.session_token)
    result = None
    for i, dim in enumerate(DIMENSIONS):
        result = await service.submit_dimension(
            user=user, session_token=session.session_token, dimension_name=dim,
            selected_profession_ids=[] if i == 2 else [7],
            selection_type="not_selected" if i == 2 else "selected",
            reasoning_text="Saya suka merancang sistem dan memecahkan masalah.",
        )
    return result


async def test_fourth_dimension_completes_the_session(db, make_user, make_session):
    user = make_user(balance=3)
    session = make_session(user, candidates=(7, 9, 13))

    result = await _answer_all(db, user, session)

    assert result.status == "completed"
    assert [p.profession_id for p in result.top_2_professions] == [7, result.top_2_professions[1].profession_id]
    assert len(result.top_2_professions) == 2
    db.refresh(session)
    assert session.status == "completed"
    history = db.query(KenaliDiriHistory).filter(KenaliDiriHistory.detail_session_id == session.id).one()
    assert history.status == "completed"
    rec = db.query(CareerRecommendation).filter(CareerRecommendation.test_session_id == session.id).one()
    assert rec.top_profession1_id == 7
    assert rec.recommendations_data["recommended_professions"][0]["match_reasoning"] == "Cocok karena kamu suka sistem."
    profile = db.query(UserCareerProfile).filter(UserCareerProfile.user_id == user.id).one()
    assert profile.riasec_code == "IRC"


async def test_narrative_failure_still_leaves_one_recommendation(db, make_user, make_session, monkeypatch):
    def boom(self, ids):
        raise RuntimeError("profession lookup failed")

    monkeypatch.setattr(ProfessionRepository, "get_profession_contexts_for_recommendation", boom)
    user = make_user(balance=3)
    session = make_session(user, candidates=(7, 9, 13))

    result = await _answer_all(db, user, session)

    assert result.status == "completed"
    db.refresh(session)
    assert session.status == "completed"
    recs = db.query(CareerRecommendation).filter(CareerRecommendation.test_session_id == session.id).all()
    assert len(recs) == 1
    assert [p["profession_id"] for p in recs[0].recommendations_data["recommended_professions"]][0] == 7


async def test_resubmitting_after_a_failed_scoring_retries_it(db, make_user, make_session, monkeypatch):
    user = make_user(balance=3)
    session = make_session(user, candidates=(7, 9, 13))
    real_finalize = IkigaiService._finalize_ikigai
    calls = {"n": 0}

    async def flaky(self, s, resp):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("LLM down")
        return await real_finalize(self, s, resp)

    monkeypatch.setattr(IkigaiService, "_finalize_ikigai", flaky)

    with pytest.raises(HTTPException) as exc:
        await _answer_all(db, user, session)
    assert exc.value.status_code == 500

    result = await IkigaiService(db).submit_dimension(
        user=user, session_token=session.session_token, dimension_name="what_you_can_be_paid_for",
        selected_profession_ids=[7], selection_type="selected",
        reasoning_text="Saya suka merancang sistem dan memecahkan masalah.",
    )

    assert result.status == "completed"
    db.refresh(session)
    assert session.status == "completed"


async def test_failed_scoring_is_503_and_keeps_session_open(db, make_user, make_session, monkeypatch):
    user = make_user(balance=3)
    session = make_session(user, candidates=(7, 9, 13))
    good = ikigai_service.career_profile_ai_service.score_ikigai_batch

    async def flaky(dimension_name, user_reasoning_text, profession_contexts):
        if dimension_name == "what_the_world_needs":
            raise RuntimeError("LLM down")
        return await good(dimension_name, user_reasoning_text, profession_contexts)

    monkeypatch.setattr(ikigai_service.career_profile_ai_service, "score_ikigai_batch", flaky)
    with pytest.raises(HTTPException) as exc:
        await _answer_all(db, user, session)

    assert exc.value.status_code == 503
    assert exc.value.detail["error"] == "ikigai_scoring_unavailable"
    db.refresh(session)
    assert session.status == "ikigai_ongoing"
    assert db.query(CareerRecommendation).filter(CareerRecommendation.test_session_id == session.id).count() == 0

    monkeypatch.setattr(ikigai_service.career_profile_ai_service, "score_ikigai_batch", good)
    result = await IkigaiService(db).submit_dimension(
        user=user, session_token=session.session_token, dimension_name=DIMENSIONS[-1],
        selected_profession_ids=[7], selection_type="selected", reasoning_text="x" * 20,
    )
    assert result.status == "completed"


async def test_scorer_raises_instead_of_flat_scores(monkeypatch):
    from app.api.v1.features.career_profile.services.ai_service import career_profile_ai_service as ai

    monkeypatch.setattr(ai, "call_ai_json", AsyncMock(side_effect=RuntimeError("no key")))
    with pytest.raises(RuntimeError):
        await type(ai).score_ikigai_batch(ai, "what_you_love", "teks", [{"profession_id": 7, "name": "A"}])

    monkeypatch.setattr(ai, "call_ai_json", AsyncMock(return_value={"oops": 1}))
    with pytest.raises(ValueError):
        await type(ai).score_ikigai_batch(ai, "what_you_love", "teks", [{"profession_id": 7, "name": "A"}])


async def test_submit_after_completion_says_completed(db, make_user, make_session):
    """A retry of the last answer after the server already finished (the
    first response was lost) gets a code the app can act on."""
    user = make_user(balance=3)
    session = make_session(user, candidates=(7, 9, 13))
    await _answer_all(db, user, session)

    with pytest.raises(HTTPException) as exc:
        await IkigaiService(db).submit_dimension(
            user=user, session_token=session.session_token, dimension_name=DIMENSIONS[-1],
            selected_profession_ids=[7], selection_type="selected", reasoning_text="x" * 20,
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["error"] == "session_already_completed"


@pytest.mark.parametrize("answer", [
    [],
    [{"profession_id": 7, "r_raw": 0.8}],
    [{"profession_id": 7, "r_raw": 0.8}, {"profession_id": 9}],
], ids=["empty", "missing-profession", "missing-r_raw"])
async def test_scorer_rejects_incomplete_answers(monkeypatch, answer):
    from app.api.v1.features.career_profile.services.ai_service import career_profile_ai_service as ai

    monkeypatch.setattr(ai, "call_ai_json", AsyncMock(return_value=answer))
    with pytest.raises(ValueError):
        await type(ai).score_ikigai_batch(
            ai, "what_you_love", "teks", [{"profession_id": 7, "name": "A"}, {"profession_id": 9, "name": "B"}])


async def test_scorer_accepts_string_ids(monkeypatch):
    from app.api.v1.features.career_profile.services.ai_service import career_profile_ai_service as ai

    monkeypatch.setattr(ai, "call_ai_json", AsyncMock(return_value=[
        {"profession_id": "7", "r_raw": 0.8}, {"profession_id": "9", "r_raw": 0.2}]))
    out = await type(ai).score_ikigai_batch(
        ai, "what_you_love", "teks", [{"profession_id": 7, "name": "A"}, {"profession_id": 9, "name": "B"}])
    assert sorted((r["profession_id"], r["r_raw"]) for r in out) == [(7, 0.8), (9, 0.2)]


async def test_submit_while_scoring_is_409_not_a_wait(engine):
    """A duplicate submit while another request holds the session (scoring
    with the LLM) must answer at once: the DB session is synchronous, so a
    blocking lock wait would freeze the event loop the holder needs."""
    import uuid
    from datetime import datetime, timezone

    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.api.v1.features.career_profile.models.session import CareerProfileTestSession
    from app.db.models.user import User

    setup = Session(bind=engine)
    user = User(id=uuid.uuid4(), fullname="Siswa Uji", email=f"{uuid.uuid4().hex}@example.com",
                password="x", phone_number="0812", is_verified=True)
    setup.add(user)
    setup.flush()
    session = CareerProfileTestSession(
        user_id=user.id, session_token=str(uuid.uuid4()), persona_type="PATHFINDER",
        test_goal="RECOMMENDATION", uses_ikigai=True, status="ikigai_ongoing",
        ikigai_unlocked_at=datetime.now(timezone.utc))
    setup.add(session)
    setup.commit()
    user_id, session_id, token = user.id, session.id, session.session_token
    setup.close()

    holder, other = Session(bind=engine), Session(bind=engine)
    try:
        holder.execute(text("SELECT id FROM careerprofile_test_sessions WHERE id = :i FOR UPDATE"),
                       {"i": session_id})
        other.execute(text("SET lock_timeout = '2s'"))  # RED fails instead of hanging
        with pytest.raises(HTTPException) as exc:
            await IkigaiService(other).submit_dimension(
                user=other.get(User, user_id), session_token=token, dimension_name=DIMENSIONS[0],
                selected_profession_ids=[], selection_type="not_selected", reasoning_text="x" * 20)
        assert exc.value.status_code == 409
        assert exc.value.detail["error"] == "ikigai_scoring_in_progress"
    finally:
        holder.rollback(); other.rollback(); holder.close(); other.close()
        clean = Session(bind=engine)
        clean.query(CareerProfileTestSession).filter(CareerProfileTestSession.id == session_id).delete()
        clean.query(User).filter(User.id == user_id).delete()
        clean.commit()
        clean.close()
