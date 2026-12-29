"""POST /api/v1/cv/score: findings point at real text and never invent facts."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.features.cv import router as cv_router
from app.api.v1.features.cv.llm import LLMError, LLMResult, get_llm
from app.core.config import settings

KEY = "internal-test-key"
B1 = "Bertanggung jawab atas data penjualan 1.200 baris"
B2 = "Menyusun laporan mingguan yang dipakai 3 tim"
SUMMARY = "Mahasiswa Statistika. Suka data."


def _req(**over):
    body = {
        "language": "id", "target_position": "Data Analyst",
        "education": [{"level": "S1", "program": "Statistika", "ongoing": True, "graduation": "2027-08"}],
        "summary": SUMMARY,
        "items": [{"id": "a1", "section": "experience", "title": "Intern", "name": "Magang Analis",
                   "organization": "PT Contoh", "original": "Membersihkan data penjualan 1.200 baris dengan Python",
                   "bullets": [B1, B2]}],
    }
    body.update(over)
    return body


def _post(monkeypatch, *replies, body=None, key=KEY):
    monkeypatch.setattr(settings, "CV_INTERNAL_KEY", KEY, raising=False)
    calls = []

    async def fake_llm(messages, timeout):
        calls.append(messages)
        r = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, LLMResult) else LLMResult(json.dumps(r), "stop", {"completion_tokens": 9})

    app = FastAPI()
    app.include_router(cv_router.router, prefix="/api/v1")
    app.dependency_overrides[get_llm] = lambda: fake_llm
    res = TestClient(app).post("/api/v1/cv/score", json=body or _req(), headers={"X-Internal-Key": key})
    return res, calls


def _bullet(index=0, issue="Berupa tugas, bukan aksi.", suggestion="", id="a1"):
    return {"id": id, "index": index, "issue": issue, "suggestion": suggestion}


def test_finding_carries_the_text_it_is_about(monkeypatch):
    good = "Membersihkan 1.200 baris data penjualan dengan Python"
    res, _ = _post(monkeypatch, {"summary": None, "bullets": [_bullet(suggestion=good)]})
    assert res.status_code == 200, res.text
    assert res.json()["findings"] == [
        {"id": "a1", "before": B1, "issue": "Berupa tugas, bukan aksi.", "suggestion": good}]


def test_invented_number_drops_the_suggestion_but_keeps_the_issue(monkeypatch):
    res, _ = _post(monkeypatch, {"summary": None, "bullets": [
        _bullet(suggestion="Membersihkan 1.200 baris data dan menaikkan akurasi 25%")]})
    f = res.json()["findings"][0]
    assert f["suggestion"] == "" and f["issue"]


def test_bullet_may_not_borrow_a_number_from_another_activity(monkeypatch):
    items = _req()["items"] + [{"id": "a2", "name": "Lomba", "original": "500 peserta", "bullets": ["Mengikuti lomba"]}]
    res, _ = _post(monkeypatch, {"summary": None, "bullets": [
        _bullet(suggestion="Mengolah data 500 peserta")]}, body=_req(items=items))
    assert res.json()["findings"][0]["suggestion"] == ""


def test_summary_suggestion_guards(monkeypatch):
    ok = "Mahasiswa S1 Statistika yang menuju posisi Data Analyst. Membersihkan 1.200 baris data penjualan."
    res, _ = _post(monkeypatch, {"summary": {"issue": "Terlalu umum.", "suggestion": ok}, "bullets": []})
    assert res.json()["findings"] == [
        {"id": "summary", "before": SUMMARY, "issue": "Terlalu umum.", "suggestion": ok}]
    bad = "Lulusan Statistika yang menuju posisi Data Analyst. Suka data."
    res, _ = _post(monkeypatch, {"summary": {"issue": "Terlalu umum.", "suggestion": bad}, "bullets": []})
    assert res.json()["findings"][0]["suggestion"] == ""


def test_unknown_repeated_and_malformed_findings_are_ignored(monkeypatch):
    res, _ = _post(monkeypatch, {"summary": "x", "bullets": [
        _bullet(id="zz"), _bullet(index=9), _bullet(index=-1), _bullet(index=True), _bullet(index="0"), "x",
        _bullet(issue=""), _bullet(index=1), _bullet(index=1, issue="lagi")]})
    assert [f["before"] for f in res.json()["findings"]] == [B2]


def test_same_text_is_not_a_suggestion(monkeypatch):
    res, _ = _post(monkeypatch, {"summary": None, "bullets": [_bullet(index=1, suggestion=B2)]})
    assert res.json()["findings"][0]["suggestion"] == ""


def test_retry_then_give_up(monkeypatch):
    res, calls = _post(monkeypatch, LLMResult("nope", "stop", {}), {"summary": None, "bullets": []})
    assert res.status_code == 200 and len(calls) == 2 and res.json()["findings"] == []
    res, calls = _post(monkeypatch, LLMError("x"))
    assert res.status_code == 503 and len(calls) == 2


def test_missing_bullets_list_is_not_a_clean_review(monkeypatch):
    res, _ = _post(monkeypatch, {"hello": 1})
    assert res.status_code == 503


def test_key_and_input(monkeypatch):
    assert _post(monkeypatch, {}, key="x")[0].status_code == 401
    assert _post(monkeypatch, {}, body=_req(items=[], summary=""))[0].status_code == 422


def test_new_claims_and_advice_never_reach_the_cv(monkeypatch):
    for text in ("Membersihkan data penjualan untuk memastikan akurasi laporan strategis",
                 "Membersihkan data penjualan, sebutkan alatnya"):
        res, _ = _post(monkeypatch, {"summary": None, "bullets": [_bullet(suggestion=text)]})
        assert res.json()["findings"][0]["suggestion"] == "", text
