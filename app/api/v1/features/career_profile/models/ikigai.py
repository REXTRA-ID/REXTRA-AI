from sqlalchemy import Column, BigInteger, Boolean, String, Integer, ForeignKey, CheckConstraint, TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from app.db.base import Base

class IkigaiCandidateProfession(Base):
    """
    Menyimpan hasil ekspansi profesi dari RIASEC untuk digunakan oleh Ikigai.
    """
    __tablename__ = "ikigai_candidate_professions"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    test_session_id = Column(
        BigInteger,
        ForeignKey("careerprofile_test_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )
    candidates_data = Column(JSONB, nullable=False)
    total_candidates = Column(Integer, default=0)
    generation_strategy = Column(String(50), nullable=True)
    # Go names this column generated_at.
    created_at = Column("generated_at", TIMESTAMP(timezone=True), server_default=func.now())

class IkigaiResponse(Base):
    """
    Menyimpan jawaban user untuk 4 dimensi Ikigai.
    Row di-INSERT saat user mulai Ikigai (kosong/placeholder).
    Diisi bertahap per dimensi via UPDATE.
    One-to-one dengan careerprofile_test_sessions.
    """
    __tablename__ = "ikigai_responses"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    test_session_id = Column(
        BigInteger,
        ForeignKey("careerprofile_test_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )

    # Format per kolom dimensi (identik):
    # {
    #   "selected_profession_id": int | null,
    #   "selection_type": "selected" | "not_selected",
    #   "reasoning_text": str,
    #   "answered_at": "ISO8601"
    # }
    # {} saat baru di-INSERT (kolom NOT NULL di tabel Go), diisi via UPDATE per dimensi.
    # Kosong ({}) dibaca sebagai "belum dijawab".
    dimension_1_love        = Column(JSONB, nullable=False, default=dict, name="dimension1_love")
    dimension_2_good_at     = Column(JSONB, nullable=False, default=dict, name="dimension2_good_at")
    dimension_3_world_needs = Column(JSONB, nullable=False, default=dict, name="dimension3_world_needs")
    dimension_4_paid_for    = Column(JSONB, nullable=False, default=dict, name="dimension4_paid_for")

    completed    = Column(Boolean, nullable=False, default=False)
    created_at   = Column(TIMESTAMP(timezone=True), server_default=func.now())
    completed_at = Column(TIMESTAMP(timezone=True), nullable=True)


class IkigaiDimensionScores(Base):
    """
    Skor per dimensi untuk semua kandidat profesi.
    INSERT sekali setelah 4 dimensi selesai dan AI scoring batch selesai.
    Immutable â€” tidak pernah di-UPDATE.
    Data intermediate â€” dapat dihapus setelah 6â€“12 bulan untuk menghemat storage.
    One-to-one dengan careerprofile_test_sessions.
    """
    __tablename__ = "ikigai_dimension_scores"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    test_session_id = Column(
        BigInteger,
        ForeignKey("careerprofile_test_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )
    scores_data = Column(JSONB, nullable=False)
    calculated_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    ai_model_used = Column(String(50), default="gemini-1.5-flash")
    total_api_calls = Column(Integer, default=4)

    __table_args__ = (
        CheckConstraint("total_api_calls BETWEEN 1 AND 20", name="chk_valid_api_calls"),
    )


class IkigaiTotalScores(Base):
    """
    Skor total agregasi dari 4 dimensi untuk semua kandidat profesi.
    INSERT sekali setelah agregasi selesai.
    Immutable dan PERMANEN â€” tidak pernah dihapus (bagian dari riwayat user).
    One-to-one dengan careerprofile_test_sessions.
    """
    __tablename__ = "ikigai_total_scores"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    test_session_id = Column(
        BigInteger,
        ForeignKey("careerprofile_test_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )
    scores_data = Column(JSONB, nullable=False)
    top_profession1_id = Column(BigInteger, nullable=True, name="top_profession1_id")
    top_profession2_id = Column(BigInteger, nullable=True, name="top_profession2_id")
    # Go names this column created_at.
    calculated_at = Column("created_at", TIMESTAMP(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "top_profession1_id IS NULL OR top_profession2_id IS NULL OR "
            "top_profession1_id != top_profession2_id",
            name="chk_different_top_professions"
        ),
    )

