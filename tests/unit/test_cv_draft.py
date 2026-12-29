"""POST /api/v1/cv/draft: internal key, model output checks, failure modes."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.features.cv import router as cv_router
from app.api.v1.features.cv.llm import LLMError, LLMResult, get_llm
from app.core.config import settings

KEY = "internal-test-key"


def _req(**over):
    body = {
        "language": "id",
        "target_position": "Data Analyst",
        "education": [{"level": "S1", "program": "Statistika"}],
        "activities": [
            {"id": "a1", "category": "Magang", "name": "Magang Analis Data", "role": "Intern",
             "organization": "PT Contoh", "start": "2025-01", "end": "2025-06",
             "activities": "Membersihkan data penjualan 1.200 baris dengan Python",
             "outcomes": "Laporan mingguan dipakai 3 tim"},
            {"id": "a2", "category": "Proyek", "name": "Dashboard Kampus", "role": "Ketua",
             "organization": "", "start": "2024-03", "end": "", "activities": "Membuat dashboard",
             "outcomes": "Dipakai 40 dosen"},
        ],
    }
    body.update(over)
    return body


def _client(replies, monkeypatch, key=KEY):
    monkeypatch.setattr(settings, "CV_INTERNAL_KEY", key, raising=False)
    calls = []

    async def fake_llm(messages, timeout):
        calls.append(messages)
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply

    app = FastAPI()
    app.include_router(cv_router.router, prefix="/api/v1")
    app.dependency_overrides[get_llm] = lambda: fake_llm
    return TestClient(app), calls


def _ok(payload, finish="stop"):
    return LLMResult(json.dumps(payload), finish, {"prompt_tokens": 10, "completion_tokens": 20})


GOOD = {
    "summary": "Mahasiswa S1 Statistika yang mengolah 1.200 baris data penjualan.",
    "items": [
        {"id": "a1", "relevant": True, "bullets": [
            "Membersihkan 1.200 baris data penjualan dengan Python",
            "Menyusun laporan mingguan yang dipakai 3 tim"]},
        {"id": "a2", "relevant": True, "bullets": ["Memimpin pembuatan dashboard yang dipakai 40 dosen"]},
    ],
    "questions": [{"id": "a2", "question": "Berapa anggota timmu?"}],
}


def _post(client, body=None, key=KEY):
    headers = {"X-Internal-Key": key} if key is not None else {}
    return client.post("/api/v1/cv/draft", json=body or _req(), headers=headers)


def test_valid_draft_is_returned(monkeypatch):
    client, calls = _client([_ok(GOOD)], monkeypatch)
    res = _post(client)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["summary"].startswith("Mahasiswa S1")
    assert [i["id"] for i in data["items"]] == ["a1", "a2"]
    assert data["items"][0]["bullets"][1] == "Menyusun laporan mingguan yang dipakai 3 tim"
    assert data["questions"] == [{"id": "a2", "question": "Berapa anggota timmu?"}]
    assert data["rejected_bullets"] == 0
    assert data["usage"]["completion_tokens"] == 20
    assert len(calls) == 1


def test_personal_data_is_not_sent_to_the_model(monkeypatch):
    client, calls = _client([_ok(GOOD)], monkeypatch)
    _post(client)
    sent = json.dumps(calls[0])
    assert "Data Analyst" in sent and "Statistika" in sent
    for field in ("email", "phone", "city", "fullname"):
        assert field not in sent


def test_missing_or_wrong_key_is_refused(monkeypatch):
    client, calls = _client([_ok(GOOD)], monkeypatch)
    assert _post(client, key=None).status_code == 401
    assert _post(client, key="wrong").status_code == 401
    assert calls == []


def test_unset_key_fails_closed(monkeypatch):
    client, calls = _client([_ok(GOOD)], monkeypatch, key="")
    assert _post(client, key="").status_code == 503
    assert calls == []


def test_invented_number_drops_the_bullet(monkeypatch):
    bad = json.loads(json.dumps(GOOD))
    bad["items"][1]["bullets"] = ["Dashboard diakses 500+ pengguna", "Memimpin pembuatan dashboard"]
    client, _ = _client([_ok(bad)], monkeypatch)
    data = _post(client).json()
    assert data["items"][1]["bullets"] == ["Memimpin pembuatan dashboard"]
    assert data["rejected_bullets"] == 1


def test_number_from_another_activity_is_rejected(monkeypatch):
    bad = json.loads(json.dumps(GOOD))
    # 1.200 belongs to a1, not to a2.
    bad["items"][1]["bullets"] = ["Mengolah 1.200 baris data untuk dashboard"]
    client, _ = _client([_ok(bad)], monkeypatch)
    data = _post(client).json()
    assert data["items"][1]["bullets"] == []
    assert data["rejected_bullets"] == 1


def test_summary_with_invented_number_is_dropped(monkeypatch):
    bad = dict(GOOD, summary="Analis dengan 5 tahun pengalaman.")
    client, _ = _client([_ok(bad)], monkeypatch)
    assert _post(client).json()["summary"] == ""


def test_unknown_and_missing_ids(monkeypatch):
    odd = dict(GOOD, items=[
        {"id": "zzz", "relevant": True, "bullets": ["Membuat sesuatu"]},
        {"id": "a1", "relevant": True, "bullets": ["Membersihkan data penjualan"]},
        {"id": "a1", "relevant": False, "bullets": ["duplikat"]},
    ], questions=[{"id": "zzz", "question": "?"}, {"id": "summary", "question": "Apa targetmu?"}])
    client, _ = _client([_ok(odd)], monkeypatch)
    data = _post(client).json()
    assert data["items"] == [
        {"id": "a1", "relevant": True, "bullets": ["Membersihkan data penjualan"]},
        {"id": "a2", "relevant": False, "bullets": []},
    ]
    assert data["questions"] == [{"id": "summary", "question": "Apa targetmu?"}]


def test_bullets_are_capped_at_four(monkeypatch):
    many = json.loads(json.dumps(GOOD))
    many["items"][0]["bullets"] = ["Membersihkan data", "Menulis laporan", "Membuat skrip",
                                   "Menyajikan hasil", "Merapikan arsip"]
    client, _ = _client([_ok(many)], monkeypatch)
    body = _req()
    # Six facts written, so only the overall limit of four applies.
    body["activities"][0]["activities"] = ("Membersihkan data. Menulis laporan. Membuat skrip. "
                                           "Menyajikan hasil. Merapikan arsip.")
    body["activities"][0]["outcomes"] = "Laporan mingguan dipakai 3 tim"
    r = client.post("/api/v1/cv/draft", json=body, headers={"X-Internal-Key": KEY})
    assert len(r.json()["items"][0]["bullets"]) == 4


def test_broken_json_is_retried_once(monkeypatch):
    client, calls = _client([LLMResult("{not json", "stop", {}), _ok(GOOD)], monkeypatch)
    assert _post(client).status_code == 200
    assert len(calls) == 2


def test_cut_off_output_counts_as_failure(monkeypatch):
    client, calls = _client([_ok(GOOD, finish="length")], monkeypatch)
    res = _post(client)
    assert res.status_code == 503
    assert res.json()["detail"]["error"] == "cv_ai_unavailable"
    assert len(calls) == 2


def test_model_outage_is_503(monkeypatch):
    client, _ = _client([LLMError("boom")], monkeypatch)
    res = _post(client)
    assert res.status_code == 503
    assert "Coba lagi" in res.json()["detail"]["message"]


@pytest.mark.parametrize("body", [
    _req(language="fr"),
    _req(target_position=""),
    _req(activities=[]),
    _req(activities=[_req()["activities"][0], _req()["activities"][0]]),
    _req(activities=[dict(_req()["activities"][0], start="2025-13")]),
])
def test_bad_requests_are_422(monkeypatch, body):
    client, calls = _client([_ok(GOOD)], monkeypatch)
    assert _post(client, body).status_code == 422
    assert calls == []
