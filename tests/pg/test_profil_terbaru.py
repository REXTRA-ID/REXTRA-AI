"""Profil karier aktif selalu mengikuti tes paling baru yang punya hasil.

Hanya pencarian profesi yang ditiru; semua tulisan masuk ke Postgres.
"""
from datetime import datetime, timezone

from app.api.v1.features.career_profile.models.riasec import RIASECQuestionSet, RIASECResult
from app.api.v1.features.career_profile.models.user_career_profile import UserCareerProfile
from app.api.v1.features.career_profile.schemas.riasec import RIASECAnswerItem
from app.api.v1.features.career_profile.services import riasec_service
from app.api.v1.features.career_profile.services.riasec_service import RIASECService
from app.api.v1.features.career_profile.services.user_career_profile_service import (
    UserCareerProfileService,
)


def _active(db, user) -> list[tuple[int, str | None, int | None]]:
    db.expire_all()
    rows = (
        db.query(UserCareerProfile)
        .filter(UserCareerProfile.user_id == user.id, UserCareerProfile.is_active.is_(True))
        .all()
    )
    return [(r.test_session_id, r.riasec_code, r.top_profession1_id) for r in rows]


def _submit(db, user, session, monkeypatch):
    """Kirim 72 jawaban yang menghasilkan kode IRC."""
    monkeypatch.setattr(
        riasec_service, "expand_profession_candidates",
        lambda **_: [
            {"profession_id": i, "display_order": i, "expansion_tier": 1} for i in (1, 2, 3)
        ],
    )
    ids = list(range(1, 73))
    db.add(RIASECQuestionSet(test_session_id=session.id, question_ids=ids))
    db.flush()
    # I 36, R 35, C 34, sisanya 24: tiga huruf, urut I-R-C.
    sisa = {"I": 0, "R": 1, "C": 2}

    def nilai(question_id: int) -> int:
        tipe = riasec_service.riasec_type_for(question_id)
        if tipe not in sisa:
            return 2
        if sisa[tipe]:
            sisa[tipe] -= 1
            return 2
        return 3

    now = datetime.now(timezone.utc)
    answers = [
        RIASECAnswerItem(
            question_id=i,
            answer_value=nilai(i),
            answered_at=now,
        )
        for i in ids
    ]
    return RIASECService(db).submit_riasec_test(user, session.session_token, answers)


def test_hasil_riasec_baru_langsung_jadi_profil(db, make_user, make_session, monkeypatch):
    user = make_user()
    lama = make_session(user)
    UserCareerProfileService(db).activate_latest(user.id, lama, riasec_code="SEC", top_profession1_id=7)
    db.commit()

    baru = make_session(user, status="riasec_ongoing", candidates=None)
    result = _submit(db, user, baru, monkeypatch)

    assert result["riasec_code_info"]["riasec_code"] == "IRC"
    # Belum ada rekomendasi sampai Ikigai selesai.
    assert _active(db, user) == [(baru.id, "IRC", None)]


def test_menyelesaikan_ikigai_mengisi_baris_yang_sama(db, make_user, make_session):
    user = make_user()
    session = make_session(user)
    svc = UserCareerProfileService(db)
    svc.activate_latest(user.id, session, riasec_code="IRC")
    svc.activate_latest(user.id, session, riasec_code="IRC", top_profession1_id=7, top_profession2_id=9)

    assert _active(db, user) == [(session.id, "IRC", 7)]
    assert db.query(UserCareerProfile).filter(UserCareerProfile.user_id == user.id).count() == 1


def test_tes_lama_yang_dituntaskan_tidak_menggeser_yang_lebih_baru(db, make_user, make_session):
    user = make_user()
    lama, baru = make_session(user), make_session(user)
    svc = UserCareerProfileService(db)
    svc.activate_latest(user.id, lama, riasec_code="SEC")
    svc.activate_latest(user.id, baru, riasec_code="IRC")
    svc.activate_latest(user.id, lama, riasec_code="SEC", top_profession1_id=7)

    assert _active(db, user) == [(baru.id, "IRC", None)]


def test_profil_pengguna_lain_tidak_tersentuh(db, make_user, make_session):
    a, b = make_user(), make_user()
    svc = UserCareerProfileService(db)
    sa, sb = make_session(a), make_session(b)
    svc.activate_latest(a.id, sa, riasec_code="SEC")
    svc.activate_latest(b.id, sb, riasec_code="IRC")

    assert _active(db, a) == [(sa.id, "SEC", None)]


def test_membuka_hasil_lama_tidak_mengubah_profil(db, make_user, make_session):
    user = make_user()
    lama, baru = make_session(user), make_session(user)
    db.add(RIASECResult(
        test_session_id=lama.id, score_r=48, score_i=60, score_a=24, score_s=24,
        score_e=24, score_c=36, riasec_code_id=1, riasec_code_type="triple",
    ))
    UserCareerProfileService(db).activate_latest(user.id, baru, riasec_code="SEC")
    db.commit()

    RIASECService(db).get_result(lama.session_token, user)

    assert _active(db, user) == [(baru.id, "SEC", None)]
