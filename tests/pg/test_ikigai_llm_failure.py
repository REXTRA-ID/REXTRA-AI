"""An LLM that answers with nothing must not turn into paid placeholder content
or fake scores: the request fails, the payment stays, a retry regenerates."""
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.api.v1.features.career_profile.services import ikigai_service as mod
from app.api.v1.features.career_profile.services.ikigai_service import IkigaiService
from tests.pg.conftest import balance_of, ledger_rows

DIMS = ("what_you_love", "what_you_are_good_at", "what_the_world_needs",
        "what_you_can_be_paid_for")


def _item(pid):
    item = {"profession_id": pid}
    for d in DIMS:
        item[d] = f"Deskripsi {d} {pid}"
        item[f"{d}_option"] = f"Opsi {d} {pid}"
    return item


def _get(obj, key):
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


@pytest.fixture(autouse=True)
def fake_cache(monkeypatch):
    store = {}
    monkeypatch.setattr(mod, "cache_get_raw", lambda k: store.get(k))
    monkeypatch.setattr(mod, "cache_set_raw", lambda k, v, ttl=None: store.__setitem__(k, v))
    return store


@pytest.fixture
def llm(monkeypatch):
    stub = AsyncMock(return_value=[])
    monkeypatch.setattr(mod.career_profile_ai_service, "generate_ikigai_content", stub)
    monkeypatch.setattr(
        mod.ProfessionRepository, "get_profession_contexts_for_ikigai",
        lambda self, ids: [{"profession_id": i, "name": f"Profesi {i}"} for i in ids])
    monkeypatch.setattr(
        mod.ProfessionExpansionService, "get_candidates_with_details",
        lambda self, sid: {"candidates": [
            {"profession_id": 7, "display_order": 1}, {"profession_id": 9, "display_order": 2}]})
    return stub


async def test_empty_llm_answer_is_503_and_not_cached(db, make_user, make_session, llm, fake_cache):
    user = make_user(balance=5)
    session = make_session(user)
    service = IkigaiService(db)

    with pytest.raises(HTTPException) as exc:
        await service.start_ikigai_session(user=user, session_token=session.session_token)

    assert exc.value.status_code == 503
    assert exc.value.detail["error"] == "ikigai_content_unavailable"
    assert fake_cache == {}
    db.refresh(session)
    assert session.status == "ikigai_ongoing"
    assert balance_of(db, user) == 2

    llm.return_value = [_item(7), _item(9)]
    content = await service.start_ikigai_session(user=user, session_token=session.session_token)

    assert balance_of(db, user) == 2
    assert [(r.direction, r.amount) for r in ledger_rows(db, user)] == [("OUT", 3)]
    options = [_get(_get(c, "dimension_options"), "what_you_love") for c in content.candidates_with_content]
    assert options == ["Opsi what_you_love 7", "Opsi what_you_love 9"]


async def test_llm_missing_one_candidate_is_503(db, make_user, make_session, llm):
    user = make_user(balance=5)
    session = make_session(user)
    llm.return_value = [_item(7)]

    with pytest.raises(HTTPException) as exc:
        await IkigaiService(db).start_ikigai_session(user=user, session_token=session.session_token)
    assert exc.value.status_code == 503


async def test_content_generator_leaves_missing_description_empty(monkeypatch):
    from app.api.v1.features.career_profile.services.ai_service import career_profile_ai_service as ai

    item = _item(7)
    del item["what_you_love"]
    monkeypatch.setattr(ai, "call_ai_json", AsyncMock(return_value=[item]))
    out = await type(ai).generate_ikigai_content(ai, [{"profession_id": 7, "name": "A"}])
    assert not out[0].get("what_you_love")
