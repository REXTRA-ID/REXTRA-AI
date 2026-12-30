"""Facts the model may not invent: graduate status, padding bullets.

The texts below come from a real draft (google/gemini-3-flash-preview,
29-12-2026) that called a current student "Lulusan" and padded short
activities to three bullets.
"""
import json

from app.api.v1.features.cv.schemas import CVDraftRequest
from app.api.v1.features.cv.service import SYSTEM_PROMPT, build_messages, check_draft

SENTIMEN = {
    "id": "a1", "category": "Proyek", "name": "Proyek Analisis Sentimen", "role": "Pengembang",
    "organization": "", "start": "2025-06", "end": "2025-07",
    "activities": "Mengklasifikasi sentimen ulasan aplikasi dengan Python.", "outcomes": "Akurasi model 87%.",
}
REAL_SENTIMEN_BULLETS = [
    "Mengklasifikasi sentimen ulasan aplikasi menggunakan Python untuk memahami persepsi pengguna.",
    "Mencapai akurasi model sebesar 87% dalam memproses data teks ulasan.",
    "Menerapkan teknik pemrosesan bahasa alami untuk menghasilkan wawasan dari data tidak terstruktur.",
]
REAL_SUMMARY = ("Lulusan S1 Statistika yang berfokus menjadi Data Analyst dengan pengalaman magang dalam "
                "mengolah data penjualan. Berkomitmen mengembangkan karier di bidang analisis data.")


def _req(ongoing=True, language="id", activities=None, education=None):
    return CVDraftRequest(
        language=language, target_position="Data Analyst",
        education=education if education is not None else
        [{"level": "S1", "program": "Statistika", "ongoing": ongoing, "graduation": "2026-08"}],
        activities=activities or [SENTIMEN],
    )


def _draft(summary="", bullets=None, aid="a1"):
    return {"summary": summary, "items": [{"id": aid, "relevant": True, "bullets": bullets or ["Membuat sesuatu"]}],
            "questions": []}


def test_education_status_is_sent_to_the_model():
    data = json.loads(build_messages(_req())[1]["content"])
    assert data["education"] == [{"level": "S1", "program": "Statistika", "ongoing": True, "graduation": "2026-08"}]


def test_prompt_rules_for_students_and_bullets():
    prompt = SYSTEM_PROMPT.lower()
    assert "lulusan" in prompt and "ongoing" in prompt
    assert "2 to 4 bullets" not in prompt
    assert "1 to 3 bullets" in prompt


def test_graduate_claim_for_a_current_student_drops_the_summary():
    out = check_draft(_req(ongoing=True), _draft(REAL_SUMMARY), {})
    assert out.summary == ""
    assert any(q.id == "summary" for q in out.questions)


def test_graduate_claim_is_kept_for_a_graduate():
    out = check_draft(_req(ongoing=False), _draft(REAL_SUMMARY), {})
    assert out.summary == REAL_SUMMARY


def test_english_graduate_words():
    for bad in ["A fresh graduate in Statistics seeking a Data Analyst role.",
                "Statistics graduate with internship experience.",
                "Graduated in Statistics from a public university.",
                "An alumnus of the Statistics program."]:
        assert check_draft(_req(language="en"), _draft(bad), {}).summary == "", bad
    good = "Statistics student expected to graduate in August 2026, aiming for a Data Analyst role."
    assert check_draft(_req(language="en"), _draft(good), {}).summary == good


def test_no_status_from_an_older_backend_keeps_the_summary():
    req = _req(education=[{"level": "S1", "program": "Statistika"}])
    assert check_draft(req, _draft(REAL_SUMMARY), {}).summary == REAL_SUMMARY


def test_bullets_are_capped_at_the_facts_written():
    out = check_draft(_req(), _draft(bullets=REAL_SENTIMEN_BULLETS), {})
    assert out.items[0].bullets == REAL_SENTIMEN_BULLETS[:2]


def test_activity_without_text_gets_one_bullet():
    bare = {**SENTIMEN, "activities": "", "outcomes": ""}
    out = check_draft(_req(activities=[bare]), _draft(bullets=["Mengembangkan proyek", "Menganalisis data"]), {})
    assert len(out.items[0].bullets) == 1


def test_decimals_and_abbreviations_do_not_split_facts():
    one = {**SENTIMEN, "activities": "Akurasi 87.5% dengan Python dll. di proyek kampus", "outcomes": ""}
    out = check_draft(_req(activities=[one]), _draft(bullets=["Mencapai akurasi 87.5% dengan Python", "Mengerjakan proyek kampus"]), {})
    # "87.5%" and "dll. di" are not sentence ends: still one fact, one bullet.
    assert len(out.items[0].bullets) == 1


def test_indonesian_graduation_phrases():
    for bad in ["Telah lulus dari S1 Statistika dan siap bekerja sebagai Data Analyst.",
                "Sudah lulus S1 Statistika."]:
        assert check_draft(_req(), _draft(bad), {}).summary == "", bad
    good = "Mahasiswa S1 Statistika yang akan lulus pada Agustus 2026."
    assert check_draft(_req(), _draft(good), {}).summary == good


REAL_SUMMARY_2 = (
    "Mahasiswa S1 Statistika yang menargetkan posisi Data Analyst dengan pengalaman magang dalam membersihkan "
    "12.000 baris data. Memiliki rekam jejak prestasi sebagai Juara 2 lomba analisis data nasional dan lulusan "
    "terbaik program studi independen data science. Berkomitmen mengembangkan karier profesional dalam pengolahan "
    "data dan analisis prediktif."
)
SOURCE_12000 = {**SENTIMEN, "activities": "Membersihkan 12.000 baris data.", "outcomes": "Juara 2 lomba."}


def test_only_the_invented_sentence_is_removed():
    out = check_draft(_req(activities=[SOURCE_12000]), _draft(REAL_SUMMARY_2.replace(
        "karier profesional dalam pengolahan data dan analisis prediktif", "karier di bidang analisis data")), {})
    assert out.summary == (
        "Mahasiswa S1 Statistika yang menargetkan posisi Data Analyst dengan pengalaman magang dalam membersihkan "
        "12.000 baris data. Berkomitmen mengembangkan karier di bidang analisis data."
    )
    assert not any(q.id == "summary" for q in out.questions)


def test_sentence_with_invented_number_is_removed_too():
    text = ("Mahasiswa S1 Statistika yang mengolah 12.000 baris data. Berpengalaman 5 tahun di bidang data. "
            "Berminat pada analisis data.")
    out = check_draft(_req(activities=[SOURCE_12000]), _draft(text), {})
    assert out.summary == "Mahasiswa S1 Statistika yang mengolah 12.000 baris data. Berminat pada analisis data."


def test_summary_left_with_one_sentence_is_dropped_with_a_question():
    out = check_draft(_req(), _draft(REAL_SUMMARY), {})
    assert out.summary == ""
    q = [q for q in out.questions if q.id == "summary"]
    assert len(q) == 1 and "tidak dipakai" in q[0].question


def test_a_result_with_a_number_outlives_the_cap():
    # Two facts written, three bullets back: the rank came last and was cut.
    contest = {**SENTIMEN, "activities": "Menganalisis data transportasi publik dan menyusun rekomendasi kebijakan.",
               "outcomes": "Juara 2 dari 85 tim."}
    out = check_draft(_req(activities=[contest]), _draft(bullets=[
        "Menganalisis data transportasi publik", "Menyusun rekomendasi kebijakan", "Meraih juara 2 dari 85 tim"]), {})
    assert out.items[0].bullets == ["Menganalisis data transportasi publik", "Meraih juara 2 dari 85 tim"]


def test_english_drafts_write_thousands_the_english_way():
    shop = {**SENTIMEN, "activities": "Membersihkan 12.000 baris data; omzet Rp1.250.000; IPK 3.612.", "outcomes": ""}
    bullets = ["Cleaned 12.000 rows of data", "Raised Rp1.250.000 in sales", "Kept a load of 1.5 hours"]
    source = {**shop, "outcomes": "1.5 jam per minggu"}
    out = check_draft(_req(language="en", activities=[source]), _draft(
        summary="Student who cleaned 12.000 rows. Aims to work with data.", bullets=bullets), {})
    assert out.items[0].bullets == [
        "Cleaned 12,000 rows of data", "Raised Rp1,250,000 in sales", "Kept a load of 1.5 hours"]
    assert out.summary.startswith("Student who cleaned 12,000 rows.")
    out = check_draft(_req(activities=[source]), _draft(bullets=["Membersihkan 12.000 baris data"]), {})
    assert out.items[0].bullets == ["Membersihkan 12.000 baris data"]


def test_prompt_rules_for_the_wording():
    text = build_messages(_req(language="en"))[0]["content"]
    for rule in ('no "you"', "Never split", "Translate", "never a comment about the user's evidence"):
        assert rule in text, rule
    assert "Translate" not in build_messages(_req())[0]["content"]


def test_every_prompt_forbids_an_added_purpose():
    from app.api.v1.features.cv.activity import ACTIVITY_PROMPT
    from app.api.v1.features.cv.score import SCORE_PROMPT
    from app.api.v1.features.cv.wording import ENGLISH_WORDS_RULE, OWN_WORDS_RULE
    assert OWN_WORDS_RULE in ACTIVITY_PROMPT
    assert "purpose" in SCORE_PROMPT and "to support" in ENGLISH_WORDS_RULE
    assert "strong background" in SYSTEM_PROMPT and "pengambilan keputusan" in SYSTEM_PROMPT


# Career lines of real summaries (30-12-2026).
FIRST = "Mahasiswa S1 Statistika yang menargetkan posisi Data Analyst."
SECOND = "Berpengalaman mengklasifikasi sentimen ulasan aplikasi dengan Python hingga akurasi 87%."


def test_a_career_line_that_adds_something_is_dropped_alone():
    for bad in ["Berfokus pada pengembangan karier di bidang analisis data dan pemrosesan data skala besar.",
                "Berfokus pada pengolahan data dan visualisasi untuk mendukung pengambilan keputusan bisnis.",
                "Tertarik berkarier di industri perbankan."]:
        out = check_draft(_req(), _draft(f"{FIRST} {SECOND} {bad}"), {})
        assert out.summary == f"{FIRST} {SECOND}", bad
        assert not any(q.id == "summary" for q in out.questions)


def test_one_sentence_is_enough_when_only_the_career_line_goes():
    out = check_draft(_req(), _draft(f"{SECOND} Berminat pada strategi bisnis."), {})
    assert out.summary == SECOND and out.questions == []


def test_a_career_line_from_the_data_stays():
    for good in ["Berorientasi pada karier di bidang analisis data.",
                 "Berfokus pada pengembangan karier sebagai Data Analyst."]:
        text = f"{FIRST} {SECOND} {good}"
        assert check_draft(_req(), _draft(text), {}).summary == text, good


def test_other_sentences_and_a_lone_sentence_are_not_career_lines():
    evidence = f"{FIRST} Menyusun laporan akurasi model secara rapi."
    assert check_draft(_req(), _draft(evidence), {}).summary == evidence
    lone = "Berfokus pada industri perbankan."
    assert check_draft(_req(), _draft(lone), {}).summary == lone


def test_an_invented_sentence_and_a_career_line_leave_the_rest():
    out = check_draft(_req(activities=[SOURCE_12000]), _draft(REAL_SUMMARY_2), {})
    assert out.summary.endswith("12.000 baris data.") and out.summary.count(".") == 2
    assert not any(q.id == "summary" for q in out.questions)
