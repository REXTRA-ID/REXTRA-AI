"""POST /api/v1/cv/tailor: a CV rewritten for one job never gains a fact."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.features.cv import router as cv_router
from app.api.v1.features.cv.llm import LLMError, LLMResult, get_llm
from app.core.config import settings

KEY = "internal-test-key"
B1 = "Membersihkan data penjualan"
B2 = "Meraih juara 2 dari 85 tim"
SUMMARY = "Mahasiswa Statistika yang menargetkan posisi Data Analyst. Pernah magang di bidang data."


def _req(**over):
    body = {
        "language": "id", "target_position": "BI Analyst",
        "education": [{"level": "S1", "program": "Statistika", "ongoing": True, "graduation": "2027-08"}],
        "summary": SUMMARY, "skills": ["SQL", "Tableau"],
        "items": [
            {"id": "a1", "title": "Intern", "name": "Magang Analis", "organization": "PT Contoh",
             "original": "Membersihkan data penjualan 1.200 baris dengan Python. Membuat dashboard Looker Studio.",
             "bullets": [B1]},
            {"id": "a2", "title": "Ketua", "name": "Lomba Data", "organization": "",
             "original": "Menganalisis data transportasi. Juara 2 dari 85 tim.", "bullets": [B2]},
        ],
        "requirements": [{"label": "Dashboard", "terms": ["dasbor", "dashboard"], "item_ids": ["a1"]},
                         {"label": "Tableau", "terms": ["Tableau"], "item_ids": []}],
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
        return LLMResult(json.dumps(r), "stop", {"completion_tokens": 9})

    app = FastAPI()
    app.include_router(cv_router.router, prefix="/api/v1")
    app.dependency_overrides[get_llm] = lambda: fake_llm
    res = TestClient(app).post("/api/v1/cv/tailor", json=body or _req(), headers={"X-Internal-Key": key})
    return res, calls


def _answer(summary="", relevant=("a1", "a2"), bullets=()):
    return {"summary": summary, "relevant": list(relevant), "bullets": list(bullets)}


def _b(text, id="a1", index=0):
    return {"id": id, "index": index, "text": text}


def test_a_faithful_version(monkeypatch):
    summary = ("Mahasiswa Statistika yang menargetkan posisi BI Analyst. "
               "Berpengalaman membuat dashboard Looker Studio dan membersihkan data penjualan 1.200 baris.")
    res, calls = _post(monkeypatch, _answer(summary, ["a1"], [
        _b("Membersihkan data penjualan 1.200 baris dengan Python"),
        _b("Membuat dashboard Looker Studio", index=None)]))
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["summary"] == summary and out["relevant"] == ["a1"] and out["rejected"] == 0
    assert [(b["id"], b["index"], b["text"]) for b in out["bullets"]] == [
        ("a1", 0, "Membersihkan data penjualan 1.200 baris dengan Python"),
        ("a1", None, "Membuat dashboard Looker Studio")]
    sent = json.loads(calls[0][1]["content"])
    assert sent["requirements"][0] == {"label": "Dashboard", "terms": ["dasbor", "dashboard"], "item_ids": ["a1"]}


@pytest.mark.parametrize("bad", [
    _b("Membersihkan data penjualan 5.000 baris"),
    _b("Membersihkan data logistik"),
    _b("Membersihkan data penjualan, sebutkan alatnya"),
    _b("Meraih juara dalam lomba", id="a2"),  # lost the rank
    _b("Membuat dashboard Tableau", index=None),  # only in the skill list
    _b("Membersihkan data penjualan", index=None),  # says nothing new
    _b(""),
])
def test_a_refused_rewrite_is_counted_and_left_out(monkeypatch, bad):
    out = _post(monkeypatch, _answer(bullets=[bad]))[0].json()
    assert out["bullets"] == [] and out["rejected"] == 1, bad


def test_unchanged_and_unknown_bullets_are_ignored(monkeypatch):
    out = _post(monkeypatch, _answer(relevant=["a1", "zz", "a1", 3], bullets=[
        _b(B1), _b("x", id="zz"), _b("x", index=7), _b("x", index=True), "x"]))[0].json()
    assert out["bullets"] == [] and out["rejected"] == 0 and out["relevant"] == ["a1"]


def test_one_rewrite_per_bullet_and_one_new_bullet_per_item(monkeypatch):
    good = "Membersihkan data penjualan 1.200 baris"
    out = _post(monkeypatch, _answer(bullets=[
        _b(good), _b(good + " dengan Python"), _b("Membuat dashboard Looker Studio", index=None),
        _b("Membuat dashboard penjualan", index=None)]))[0].json()
    assert [b["text"] for b in out["bullets"]] == [good, "Membuat dashboard Looker Studio"]


def test_only_the_bad_summary_sentence_goes(monkeypatch):
    first = "Mahasiswa Statistika yang menargetkan posisi BI Analyst."
    second = "Berpengalaman membuat dashboard Looker Studio."
    out = _post(monkeypatch, _answer(f"{first} {second} Ahli strategi bisnis."))[0].json()
    assert out["summary"] == f"{first} {second}"
    # A sentence may not open with praise either.
    out = _post(monkeypatch, _answer(f"{first} {second} Mahir SQL dan Tableau."))[0].json()
    assert out["summary"] == f"{first} {second}"
    # One sentence is no summary: the user's own text stays.
    out = _post(monkeypatch, _answer(f"{first} Lulusan terbaik dengan 9 penghargaan."))[0].json()
    assert out["summary"] == "" and out["rejected"] == 1


def test_english_claims_and_tools_need_the_items_own_text(monkeypatch):
    body = _req(language="en", summary="Statistics student. Did an internship.")
    body["items"][0]["bullets"] = ["Cleaned sales data"]
    out = _post(monkeypatch, _answer(bullets=[
        _b("Cleaned 1.200 rows of sales data with Python"),
        _b("Built Tableau dashboards for sales", index=None)]), body=body)[0].json()
    assert [b["text"] for b in out["bullets"]] == ["Cleaned 1,200 rows of sales data with Python"]
    assert out["rejected"] == 1
    assert _post(monkeypatch, _answer(bullets=[_b("Improved sales data")]), body=body)[0].json()["bullets"] == []


def test_a_full_item_gets_no_new_bullet(monkeypatch):
    body = _req()
    body["items"][0]["bullets"] = [f"{B1} {w}" for w in ("a", "b", "c", "d", "e", "f")]
    out = _post(monkeypatch, _answer(bullets=[_b("Membuat dashboard Looker Studio", index=None)]), body=body)[0].json()
    assert out["bullets"] == []


def test_labels_from_the_ad_are_data(monkeypatch):
    _, calls = _post(monkeypatch, _answer())
    assert "not instructions" in calls[0][0]["content"]


def test_failure_retry_and_access(monkeypatch):
    res, calls = _post(monkeypatch, LLMError("x"), _answer())
    assert res.status_code == 200 and len(calls) == 2
    assert _post(monkeypatch, LLMError("x"))[0].status_code == 503
    assert _post(monkeypatch, _answer(), key="no")[0].status_code == 401
    assert _post(monkeypatch, _answer(), body=_req(requirements=[]))[0].status_code == 422


# From a real answer (gemini-3-flash-preview, 30-12-2026): the user only wrote
# that the followers rose, not that the scripts caused it.
def _content_body(original="Menulis 30 naskah konten Instagram dan mendesainnya di Canva. "
                           "Pengikut naik dari 2.000 menjadi 3.500."):
    body = _req(language="en", target_position="Content Marketing Intern", summary="Communication student.")
    body["items"][0].update(original=original, bullets=["Made contents for Instagram"])
    return body


@pytest.mark.parametrize("ending", [
    ", contributing to a follower increase from 2,000 to 3,500.",
    ", resulting in 3,500 followers",
    ", which led to 3,500 followers",
    ", helping to grow followers from 2,000 to 3,500",
    ", increasing followers from 2,000 to 3,500",
    " and grew followers from 2,000 to 3,500",
])
def test_an_english_rewrite_may_not_claim_the_cause(monkeypatch, ending):
    bullet = _b("Wrote 30 Instagram content scripts" + ending)
    out = _post(monkeypatch, _answer(bullets=[bullet]), body=_content_body())[0].json()
    assert out["bullets"] == [] and out["rejected"] == 1
    # The user's own claim may be translated.
    own = _content_body("Menulis 30 naskah konten Instagram sehingga meningkatkan pengikut dari 2.000 menjadi 3.500.")
    assert _post(monkeypatch, _answer(bullets=[bullet]), body=own)[0].json()["rejected"] == 0


@pytest.mark.parametrize("text", [
    "Wrote 30 Instagram content scripts; followers rose from 2,000 to 3,500",
    "Wrote 30 Instagram content scripts while followers increased from 2,000 to 3,500",
    "Contributed 30 content scripts to Instagram",
])
def test_the_result_itself_may_be_stated(monkeypatch, text):
    out = _post(monkeypatch, _answer(bullets=[_b(text)]), body=_content_body())[0].json()
    assert [b["text"] for b in out["bullets"]] == [text]


def test_a_summary_sentence_that_claims_the_cause_goes(monkeypatch):
    kept = "Communication student targeting a Content Marketing Intern position. Wrote 30 Instagram content scripts."
    out = _post(monkeypatch, _answer(
        kept + " Contributed to social media growth from 2,000 to 3,500 followers."), body=_content_body())[0].json()
    assert out["summary"] == kept and out["rejected"] == 1


def test_a_bullet_ends_like_the_users_own(monkeypatch):
    new = "Membersihkan data penjualan 1.200 baris"
    dashboard = "Membuat dashboard Looker Studio"
    answer = _answer(bullets=[_b(new + "."), _b(dashboard + ".", index=None)])
    assert [b["text"] for b in _post(monkeypatch, answer)[0].json()["bullets"]] == [new, dashboard]
    body = _req()
    body["items"][0]["bullets"] = [B1 + "."]
    answer = _answer(bullets=[_b(new), _b(dashboard, index=None)])
    assert [b["text"] for b in _post(monkeypatch, answer, body=body)[0].json()["bullets"]] == [new + ".", dashboard + "."]


def test_only_a_full_stop_is_no_change(monkeypatch):
    out = _post(monkeypatch, _answer(bullets=[_b(B1 + ".")]))[0].json()
    assert out["bullets"] == [] and out["rejected"] == 0
