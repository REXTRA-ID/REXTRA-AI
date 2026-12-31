"""Ikigai calls the AI provider: only for users aged 18 or older who agreed to it."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.dependencies.auth import get_current_user
from app.api.v1.features.career_profile.routers import ikigai
from app.core.age import ai_access
from app.db.session import get_db


@pytest.mark.parametrize("born,now,want", [
    (None, "2026-12-30T05:00", "birth_date_required"),
    (date(2008, 12, 31), "2026-12-30T05:00", "age_restricted"),
    (date(2008, 12, 30), "2026-12-30T05:00", "allowed"),
    (date(2008, 12, 30), "2026-12-29T17:00", "allowed"),  # already the 30th in Jakarta
    (date(2008, 12, 30), "2026-12-29T16:59", "age_restricted"),
    (date(2008, 2, 29), "2026-02-28T05:00", "age_restricted"),
    (date(2008, 2, 29), "2026-03-01T05:00", "allowed"),
])
def test_ai_access(born, now, want):
    now = datetime.fromisoformat(now).replace(tzinfo=timezone.utc)
    assert ai_access(born, now, now) == want
    # Age comes first: someone too young is never asked for consent.
    assert ai_access(born, None, now) == ("consent_required" if want == "allowed" else want)


CALLS = [
    ("POST", "/career-profile/ikigai/start", "start_ikigai_session"),
    ("GET", "/career-profile/ikigai/content/tok", "get_ikigai_content"),
    ("POST", "/career-profile/ikigai/submit-dimension", "submit_dimension"),
    ("POST", "/career-profile/ikigai/submit-with-clicks", "submit_with_clicks"),
]


@pytest.mark.parametrize("method,path,service_method", CALLS)
@pytest.mark.parametrize("years,consent,code", [
    (17, True, "age_restricted"), (None, True, "birth_date_required"), (20, False, "consent_required"),
])
def test_ikigai_is_refused_before_the_service_runs(monkeypatch, method, path, service_method, years, consent, code):
    async def never(*_, **__):
        raise AssertionError("the service must not run")

    monkeypatch.setattr(ikigai.IkigaiService, service_method, never, raising=False)
    born = None if years is None else date.today() - timedelta(days=365 * years)
    agreed = datetime.now(timezone.utc) if consent else None
    app = FastAPI()
    app.include_router(ikigai.router)
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, role="USER", birth_date=born, ai_consent_at=agreed)
    body = {"session_token": "tok"} if method == "POST" else None
    res = TestClient(app).request(method, path, json=body)
    assert res.status_code == 403, res.text
    assert res.json()["detail"]["error"] == code and res.json()["detail"]["message"]


def test_every_ikigai_route_that_can_call_the_ai_is_covered():
    free = {"/dimensions", "/result/{session_token}"}
    paths = {r.path.removeprefix("/career-profile/ikigai") for r in ikigai.router.routes}
    assert paths - free == {"/start", "/content/{session_token}", "/submit-dimension", "/submit-with-clicks"}
