"""Fixtures for tests that need a real Postgres.

Set TEST_DATABASE_URL (a database this suite may drop and recreate, e.g.
.../rextra_ai_test). Without it every test in this folder is skipped.
"""
import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

if not TEST_DATABASE_URL:
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture(scope="session")
def engine():
    from app.db.base import Base
    from scripts.create_missing_tables import ENUM_TYPES

    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()

    eng = create_engine(url)
    # Only the models these tests touch: importing every model breaks mapper
    # configuration (ProfessionStudyProgramRel back-populates a missing property).
    import app.db.models.kenalidiri_category  # noqa: F401
    import app.db.models.kenalidiri_history  # noqa: F401
    import app.db.models.token  # noqa: F401
    import app.db.models.user  # noqa: F401
    import app.api.v1.features.career_profile.models.ikigai  # noqa: F401
    import app.api.v1.features.career_profile.models.riasec  # noqa: F401
    import app.api.v1.features.career_profile.models.session  # noqa: F401
    import app.api.v1.features.career_profile.models.result  # noqa: F401
    import app.api.v1.features.career_profile.models.user_career_profile  # noqa: F401
    with eng.begin() as conn:
        conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))
        for name, values in ENUM_TYPES.items():
            labels = ", ".join(f"'{v}'" for v in values)
            conn.execute(text(f"CREATE TYPE {name} AS ENUM ({labels})"))
    wanted = [
        "users", "token_wallet", "token_ledger", "kenalidiri_categories",
        "careerprofile_test_sessions", "kenalidiri_history", "riasec_question_sets",
        "riasec_responses", "ikigai_responses", "ikigai_candidate_professions",
        "riasec_codes", "riasec_results", "ikigai_dimension_scores", "ikigai_total_scores",
        "career_recommendations", "user_career_profiles",
    ]
    by_name = {t.name: t for t in Base.metadata.tables.values()}
    tables = [by_name[name] for name in wanted]
    Base.metadata.create_all(eng, tables=tables)
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO kenalidiri_categories (id, category_code, category_name, detail_table_name, is_active) "
            "VALUES (3, 'CAREER_PROFILE', 'Tes Profil Karier', 'careerprofile_test_sessions', true)"
        ))
        conn.execute(text(
            "INSERT INTO riasec_codes (id, riasec_code, riasec_title) VALUES (1, 'IRC', 'Investigative-Realistic-Conventional')"
        ))
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """A session whose commits are rolled back after the test."""
    conn = engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    outer.rollback()
    conn.close()


@pytest.fixture
def make_user(db):
    from app.db.models.token import TokenWallet
    from app.db.models.user import User

    def _make(balance: int | None = None) -> User:
        user = User(
            id=uuid.uuid4(),
            fullname="Siswa Uji",
            email=f"{uuid.uuid4().hex}@example.com",
            password="x",
            phone_number="0812",
            is_verified=True,
        )
        db.add(user)
        db.flush()
        if balance is not None:
            db.add(TokenWallet(
                id=uuid.uuid4(), user_id=user.id, balance=balance,
                updated_at=datetime.now(timezone.utc),
            ))
            db.flush()
        return user

    return _make


@pytest.fixture
def make_session(db):
    from app.api.v1.features.career_profile.models.ikigai import IkigaiCandidateProfession
    from app.api.v1.features.career_profile.models.session import CareerProfileTestSession

    def _make(user, status="riasec_completed", goal="RECOMMENDATION", candidates=(7, 9)) -> CareerProfileTestSession:
        s = CareerProfileTestSession(
            user_id=user.id,
            session_token=str(uuid.uuid4()),
            persona_type="PATHFINDER",
            test_goal=goal,
            uses_ikigai=goal == "RECOMMENDATION",
            status=status,
        )
        db.add(s)
        db.flush()
        if candidates is not None:
            db.add(IkigaiCandidateProfession(
                test_session_id=s.id,
                candidates_data={"candidates": [
                    {"profession_id": pid, "display_order": i + 1} for i, pid in enumerate(candidates)
                ]},
                total_candidates=len(candidates),
            ))
            db.flush()
        return s

    return _make


def balance_of(db, user) -> int | None:
    from app.db.models.token import TokenWallet

    w = db.query(TokenWallet).filter(TokenWallet.user_id == user.id).first()
    return None if w is None else w.balance


def ledger_rows(db, user):
    from app.db.models.token import TokenLedger, TokenWallet

    return (
        db.query(TokenLedger)
        .join(TokenWallet, TokenWallet.id == TokenLedger.wallet_id)
        .filter(TokenWallet.user_id == user.id)
        .all()
    )
