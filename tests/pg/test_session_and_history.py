"""Session resume/cancel, personality after free RIASEC, history scoped to the caller."""
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.v1.features.career_profile.models.riasec import RIASECCode, RIASECResult
from app.api.v1.features.career_profile.services import result_service
from app.api.v1.features.career_profile.services.result_service import ResultService
from app.api.v1.features.career_profile.services.session_service import SessionService
from app.api.v1.features.history_repo import HistoryRepository
from app.api.v1.features.history_schema import HistoryResponse


def _start(db, user, goal="RECOMMENDATION"):
    return SessionService(db).start_session(
        user=user, persona_type="BUILDER", test_goal=goal,
        uses_ikigai=goal == "RECOMMENDATION",
        target_profession_id=7 if goal == "FIT_CHECK" else None,
    )


def _finish_riasec(db, session):
    db.add(RIASECResult(
        test_session_id=session.id, score_r=40, score_i=50, score_a=20, score_s=20,
        score_e=20, score_c=30, riasec_code_id=1, riasec_code_type="triple",
    ))
    session.status = "riasec_completed"
    db.flush()


def test_session_state_returns_question_ids(db, make_user):
    user = make_user()
    started = _start(db, user)

    state = SessionService(db).get_session_state(user, started["session_token"])

    assert state["question_ids"] == started["question_ids"]
    assert state["status"] == "riasec_ongoing"
    assert state["test_goal"] == "RECOMMENDATION"
    assert state["ikigai_unlocked"] is False
    assert state["target_profession_id"] is None


def test_session_state_lists_answered_ikigai_dimensions(db, make_user, make_session):
    from app.api.v1.features.career_profile.models.ikigai import IkigaiResponse

    user = make_user()
    session = make_session(user, status="ikigai_ongoing")
    db.add(IkigaiResponse(
        test_session_id=session.id,
        dimension_1_love={"selection_type": "selected", "reasoning_text": "x"},
        dimension_2_good_at={},
        dimension_3_world_needs={"selection_type": "not_selected", "reasoning_text": "y"},
        dimension_4_paid_for={},
    ))
    db.flush()

    state = SessionService(db).get_session_state(user, session.session_token)

    assert state["ikigai_dimensions_completed"] == [
        "what_you_love", "what_the_world_needs"]


def test_session_state_without_ikigai_has_no_answered_dimensions(db, make_user):
    user = make_user()
    started = _start(db, user)
    state = SessionService(db).get_session_state(user, started["session_token"])
    assert state["ikigai_dimensions_completed"] == []


def test_session_state_of_another_user_is_404(db, make_user):
    owner, other = make_user(), make_user()
    started = _start(db, owner)

    with pytest.raises(HTTPException) as exc:
        SessionService(db).get_session_state(other, started["session_token"])
    assert exc.value.status_code == 404


def test_cancel_only_riasec_ongoing(db, make_user, make_session):
    user = make_user()
    started = _start(db, user)
    service = SessionService(db)

    result = service.cancel_session(user, started["session_token"])
    assert result == {"session_token": started["session_token"], "status": "cancelled"}

    with pytest.raises(HTTPException) as exc:
        service.cancel_session(user, started["session_token"])
    assert exc.value.status_code == 400

    done = make_session(user, status="riasec_completed")
    with pytest.raises(HTTPException) as exc:
        service.cancel_session(user, done.session_token)
    assert exc.value.status_code == 400


def test_cancelled_session_does_not_block_a_new_one(db, make_user):
    user = make_user()
    first = _start(db, user)
    SessionService(db).cancel_session(user, first["session_token"])

    second = _start(db, user, goal="FIT_CHECK")

    assert second["session_token"] != first["session_token"]
    items = HistoryRepository().list_for_user(db, user.id)
    statuses = {i["session_token"]: i["status"] for i in items}
    assert statuses[first["session_token"]] == "abandoned"


def test_conflict_includes_test_goal(db, make_user):
    user = make_user()
    _start(db, user, goal="FIT_CHECK")

    with pytest.raises(HTTPException) as exc:
        _start(db, user)

    assert exc.value.status_code == 409
    assert exc.value.detail["active_session_test_goal"] == "FIT_CHECK"
    assert exc.value.detail["message"] == (
        "Kamu masih punya tes yang belum selesai. Lanjutkan tes itu atau batalkan dulu."
    )


@pytest.mark.parametrize("born,agreed,want", [
    (date(2000, 1, 2), True, "teks AI"),
    (date(2000, 1, 2), False, "Teks REXTRA."),
    (date.today() - timedelta(days=17 * 365), True, "Teks REXTRA."),
    (None, True, "Teks REXTRA."),
])
async def test_personality_result_after_free_riasec(db, make_user, monkeypatch, born, agreed, want):
    """Open to everyone, but only adults who agreed to the use of AI get the text written by the AI."""
    ask_ai = AsyncMock(return_value="teks AI")
    monkeypatch.setattr(result_service.PersonalityService, "get_personality_about_text", ask_ai)
    user = make_user()
    user.birth_date = born
    user.ai_consent_at = datetime.now(timezone.utc) if agreed else None
    db.get(RIASECCode, 1).riasec_description = "Teks REXTRA."
    started = _start(db, user)
    session = SessionService(db).get_session_by_token(started["session_token"])
    _finish_riasec(db, session)

    result = await ResultService(db).get_personality_result(started["session_token"], user)

    assert result["riasec_code"] == "IRC"
    assert result["about_code"] == want
    assert ask_ai.await_count == (want == "teks AI")


async def test_personality_result_before_riasec_is_400(db, make_user):
    user = make_user()
    started = _start(db, user)

    with pytest.raises(HTTPException) as exc:
        await ResultService(db).get_personality_result(started["session_token"], user)
    assert exc.value.status_code == 400


def test_history_is_scoped_to_token_user(db, make_user):
    a, b = make_user(), make_user()
    sa = _start(db, a)
    sb = _start(db, b)
    repo = HistoryRepository()

    items_a = repo.list_for_user(db, a.id)
    items_b = repo.list_for_user(db, b.id)

    assert [i["session_token"] for i in items_a] == [sa["session_token"]]
    assert [i["session_token"] for i in items_b] == [sb["session_token"]]
    assert repo.get_for_user(db, a.id, items_b[0]["id"]) is None
    assert repo.get_for_user(db, a.id, items_a[0]["id"])["session_token"] == sa["session_token"]


def test_history_item_fields(db, make_user):
    user = make_user()
    started = _start(db, user, goal="FIT_CHECK")
    session = SessionService(db).get_session_by_token(started["session_token"])
    _finish_riasec(db, session)

    [item] = HistoryRepository().list_for_user(db, user.id)

    assert item["session_token"] == started["session_token"]
    assert item["test_goal"] == "FIT_CHECK"
    assert item["session_status"] == "riasec_completed"
    assert item["riasec_code"] == "IRC"
    assert item["target_profession_id"] == 7
    body = HistoryResponse.model_validate(item).model_dump()
    assert body["test_category"]["category_code"] == "CAREER_PROFILE"
    assert "user_id" not in body
