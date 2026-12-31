"""POST /api/v1/cv/job: the requirements of a pasted job ad, each with its own quote."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.features.cv import router as cv_router
from app.api.v1.features.cv.llm import LLMError, LLMResult, get_llm
from app.core.config import settings

KEY = "internal-test-key"
AD = """PT Contoh membuka lowongan UI/UX Designer.
Kualifikasi:
- Menguasai Figma   atau Sketch
- Terbiasa melakukan user research
- Mampu bekerja dalam tim
- Usia maksimal 25 tahun
Nilai tambah: memahami HTML dan CSS. Kirim lamaran ke [email]."""


def _req(quote="Menguasai Figma atau Sketch", label="Figma atau Sketch", kind="tool", priority="required",
         terms=("Figma", "Sketch")):
    return {"quote": quote, "label": label, "kind": kind, "priority": priority, "terms": list(terms)}


def _reply(*reqs, title="UI/UX Designer", **over):
    return {"company": "PT Contoh", "language": "id", "positions": [{"title": title, "requirements": list(reqs)}], **over}


def _post(monkeypatch, reply, key=KEY, text=AD):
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
    return TestClient(app).post("/api/v1/cv/job", json={"text": text}, headers={"X-Internal-Key": key}), calls


def _requirements(res):
    assert res.status_code == 200, res.text
    return [r for p in res.json()["positions"] for r in p["requirements"]]


def test_requirement_keeps_its_quote(monkeypatch):
    res, calls = _post(monkeypatch, _reply(_req()))
    body = res.json()
    assert (body["company"], body["language"]) == ("PT Contoh", "id")
    assert body["positions"][0]["title"] == "UI/UX Designer"
    assert _requirements(res) == [_req()]
    assert AD in json.loads(calls[0][1]["content"])["text"]


def test_a_quote_that_is_not_in_the_ad_is_refused(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req(quote="Menguasai Adobe XD", label="Adobe XD", terms=["Adobe XD"]), _req()))
    assert [r["label"] for r in _requirements(res)] == ["Figma atau Sketch"]


def test_a_skill_its_quote_does_not_name_is_left_to_the_user(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req(label="Photoshop", terms=["Adobe Photoshop"])))
    assert _requirements(res)[0]["kind"] == "other"


def test_the_label_may_be_a_translation_when_a_term_is_in_the_quote(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req(
        "Terbiasa melakukan user research", "Riset pengguna", "skill", "required", ["user research", "riset pengguna"])))
    assert _requirements(res)[0]["kind"] == "skill"


def test_vague_short_long_and_repeated_terms_are_dropped(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req(terms=["Figma", "figma", "x", "software", "Google", "y" * 41, 3, "Sketch"])))
    assert _requirements(res)[0]["terms"] == ["Figma", "Sketch"]


def test_broken_and_repeated_requirements_are_ignored(monkeypatch):
    res, _ = _post(monkeypatch, _reply("x", {"quote": 1}, _req(label=" "), _req(), _req(), _req(
        "Mampu bekerja dalam tim", "Kerja tim", "softskill", "penting", None or [])))
    out = _requirements(res)
    assert [r["label"] for r in out] == ["Figma atau Sketch", "Kerja tim"]
    assert (out[1]["kind"], out[1]["priority"]) == ("other", "required")


def test_not_a_job_ad_is_an_empty_answer(monkeypatch):
    for reply in ({"positions": []}, _reply(_req(quote="tidak ada"))):
        res, _ = _post(monkeypatch, reply)
        assert res.status_code == 200 and res.json()["positions"] == []


def test_company_and_title_must_come_from_the_ad(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req(), title="Data Scientist", company="PT Lain"))
    assert res.json()["company"] == ""
    assert res.json()["positions"][0]["title"] == ""


def test_limits(monkeypatch):
    lines = [f"Menguasai Alat{i:02d}" for i in range(30)]
    ad = "Lowongan Designer\n" + "\n".join(lines * 1)
    reqs = [_req(x, x.split()[1], "tool", "required", [x.split()[1]]) for x in lines]
    reply = {"positions": [{"title": "Designer", "requirements": reqs}] * 6}
    res, _ = _post(monkeypatch, reply, text=ad)
    assert len(res.json()["positions"]) == 4
    assert all(len(p["requirements"]) == 20 for p in res.json()["positions"])


@pytest.mark.parametrize("text", ["x" * 99, " " * 200, "x" * 9001])
def test_text_length(monkeypatch, text):
    res, calls = _post(monkeypatch, _reply(), text=text)
    assert res.status_code == 422 and not calls


def test_guards(monkeypatch):
    assert _post(monkeypatch, _reply(), key="salah")[0].status_code == 401
    res, _ = _post(monkeypatch, LLMError("down"))
    assert res.status_code == 503 and res.json()["detail"]["error"] == "cv_ai_unavailable"


@pytest.mark.parametrize("label, want", [
    # Labels the real model wrote; the app offers the label as a skill name.
    ("Memahami dasar HTML & CSS", "HTML & CSS"),
    ("Mahir Figma atau Sketch", "Figma atau Sketch"),
    ("Merancang wireframe", "Wireframe"),
    ("Mampu mengoperasikan Google Sheets", "Google Sheets"),
    ("Proficient in Excel", "Excel"),
    ("Design system", "Design system"),
    ("Menguasai", "Menguasai"),
])
def test_a_skill_label_is_only_the_name(monkeypatch, label, want):
    ad = f"PT Contoh membuka lowongan. Kualifikasi pelamar: {label}. " + "Kirim lamaran sebelum akhir bulan ini. " * 2
    res, _ = _post(monkeypatch, _reply(_req(label, label, "skill", "required", [])), text=ad)
    assert _requirements(res)[0]["label"] == want


def test_other_labels_are_kept(monkeypatch):
    res, _ = _post(monkeypatch, _reply(_req("Mampu bekerja dalam tim", "Mampu bekerja dalam tim", "other")))
    assert _requirements(res)[0]["label"] == "Mampu bekerja dalam tim"


# Alternatives the model lists one by one (Claude does this despite the prompt):
# a user who knows Figma must not be told that Sketch is missing.
@pytest.mark.parametrize("ad, names, want", [
    ("Mahir menggunakan Figma atau Sketch", ["Figma", "Sketch"], [["Figma", "Sketch"]]),
    ("Bisa Tableau, Power BI, atau Looker Studio", ["Tableau", "Power BI", "Looker Studio"],
     [["Tableau", "Power BI", "Looker Studio"]]),
    ("Experience with AWS or GCP", ["AWS", "GCP"], [["AWS", "GCP"]]),
    ("Menguasai Excel dan/atau Google Sheets", ["Excel", "Google Sheets"], [["Excel", "Google Sheets"]]),
    ("Menguasai Excel dan SQL", ["Excel", "SQL"], [["Excel"], ["SQL"]]),
    ("Menguasai Excel, SQL, dan Python", ["Excel", "SQL", "Python"], [["Excel"], ["SQL"], ["Python"]]),
    ("Menguasai Excel dan Figma atau Sketch", ["Excel", "Figma", "Sketch"], [["Excel"], ["Figma", "Sketch"]]),
    ("Mahir Figma atau Sketch, dan Canva", ["Figma", "Sketch", "Canva"], [["Figma", "Sketch"], ["Canva"]]),
    ("Paham HTML/CSS", ["HTML", "CSS"], [["HTML"], ["CSS"]]),
])
def test_alternatives_are_one_requirement(monkeypatch, ad, names, want):
    text = f"Lowongan contoh. Kualifikasi pelamar yang kami cari untuk posisi ini, dibaca sampai selesai ya. {ad}."
    res, _ = _post(monkeypatch, _reply(*[_req(ad, n, "tool", terms=[n]) for n in names]), text=text)
    assert [r["terms"] for r in _requirements(res)] == want


def test_joined_alternatives_read_like_the_ad(monkeypatch):
    res, _ = _post(monkeypatch, _reply(
        _req("Menguasai Figma", "Figma", terms=["Figma", "Figma Design"]), _req("Sketch", "Sketch", terms=["Sketch"])))
    assert _requirements(res) == [_req(terms=("Figma", "Sketch", "Figma Design"))]


# The ad often writes a skill in another form than a CV does.
@pytest.mark.parametrize("quote, label, kind", [
    ("write unit tests", "Unit testing", "skill"),
    ("paham insight ig", "Instagram Insights", "skill"),
    ("kelola fb dan ig", "Instagram", "skill"),
    ("write unit tests", "Load testing", "other"),
    ("paham insight ig", "Instagram Ads", "other"),
    ("riset market lokal", "Marketing", "other"),
])
def test_a_skill_may_be_written_in_another_form(monkeypatch, quote, label, kind):
    text = f"Lowongan contoh. Kualifikasi pelamar yang kami cari untuk posisi ini, dibaca sampai selesai ya: {quote}."
    res, _ = _post(monkeypatch, _reply(_req(quote, label, "skill", terms=[label])), text=text)
    assert _requirements(res)[0]["kind"] == kind


def test_long_run_of_spaces_does_not_stall_the_or_check():
    import time

    from app.api.v1.features.cv.job import _OR

    start = time.perf_counter()
    assert _OR.fullmatch(" " * 30_000 + "x") is None
    assert time.perf_counter() - start < 0.5
    for gap in (" atau ", ", atau ", " , or ", " dan/atau ", ",dan / atau "):
        assert _OR.fullmatch(gap), gap
