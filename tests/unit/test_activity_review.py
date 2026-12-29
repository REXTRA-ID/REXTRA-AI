"""POST /api/v1/cv/activity: one Portofolio activity, two texts, no invented facts."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.features.cv import router as cv_router
from app.api.v1.features.cv.llm import LLMError, LLMResult, get_llm
from app.core.config import settings

KEY = "internal-test-key"
ACT = "Saya ikut bantu bikin dashboard penjualan pakai Looker Studio."
OUT = "Dipakai 3 tim setiap minggu."


def _post(monkeypatch, reply, key=KEY, **over):
    monkeypatch.setattr(settings, "CV_INTERNAL_KEY", KEY, raising=False)
    calls = []

    async def fake_llm(messages, timeout):
        calls.append(messages)
        if isinstance(reply, Exception):
            raise reply
        return LLMResult(json.dumps(reply), "stop", {"completion_tokens": 9})

    app = FastAPI()
    app.include_router(cv_router.router, prefix="/api/v1")
    app.dependency_overrides[get_llm] = lambda: fake_llm
    body = {"name": "Magang Analis Data", "category": "Magang", "role": "Data Analyst Intern", "ongoing": False,
            "activities": ACT, "outcomes": OUT, **over}
    return TestClient(app).post("/api/v1/cv/activity", json=body, headers={"X-Internal-Key": key}), calls


def _finding(field="activities", issue="Belum jelas apa yang kamu kerjakan.", suggestion=""):
    return {"field": field, "issue": issue, "suggestion": suggestion}


def test_finding_carries_the_text_and_a_safe_rewrite(monkeypatch):
    good = "Membuat dashboard penjualan dengan Looker Studio."
    res, _ = _post(monkeypatch, {"findings": [_finding(suggestion=good)]})
    assert res.status_code == 200, res.text
    assert res.json()["findings"] == [
        {"id": "activities", "before": ACT, "issue": "Belum jelas apa yang kamu kerjakan.", "suggestion": good}]


@pytest.mark.parametrize("bad", [
    "Membuat 12 dashboard penjualan dengan Looker Studio.",
    "Membuat dashboard penjualan untuk meningkatkan efisiensi operasional.",
    "Membuat dashboard penjualan, sebutkan alat yang kamu pakai.",
])
def test_unsafe_rewrite_keeps_only_the_issue(monkeypatch, bad):
    res, _ = _post(monkeypatch, {"findings": [_finding(suggestion=bad)]})
    f = res.json()["findings"][0]
    assert f["suggestion"] == "" and f["issue"]


def test_unknown_empty_and_repeated_fields_are_ignored(monkeypatch):
    res, _ = _post(monkeypatch, {"findings": [
        _finding("role"), _finding("outcomes"), _finding(), _finding(issue="Lagi."), "x"]}, outcomes="  ")
    assert [f["id"] for f in res.json()["findings"]] == ["activities"]
    assert len(res.json()["findings"]) == 1


def test_no_findings_is_an_answer(monkeypatch):
    res, _ = _post(monkeypatch, {"findings": []})
    assert res.status_code == 200 and res.json()["findings"] == []


def test_guards(monkeypatch):
    assert _post(monkeypatch, {"findings": []}, key="salah")[0].status_code == 401
    assert _post(monkeypatch, {"findings": []}, activities=" ", outcomes="")[0].status_code == 422
    res, _ = _post(monkeypatch, LLMError("down"))
    assert res.status_code == 503 and res.json()["detail"]["error"] == "cv_ai_unavailable"
