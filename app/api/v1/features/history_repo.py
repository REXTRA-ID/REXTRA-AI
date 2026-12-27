from sqlalchemy.orm import Session
from app.db.models.kenalidiri_history import KenaliDiriHistory
from datetime import datetime, timezone

from sqlalchemy import and_

from app.api.v1.features.career_profile.models.riasec import RIASECCode, RIASECResult
from app.api.v1.features.career_profile.models.session import CareerProfileTestSession
from app.api.v1.features.career_profile.services.session_service import CAREER_PROFILE_CATEGORY_ID


def _history_item(history: KenaliDiriHistory, session, riasec_code) -> dict:
    return {
        "id": history.id,
        "test_category": history.test_category,
        "status": history.status,
        "started_at": history.started_at,
        "completed_at": history.completed_at,
        "session_token": session.session_token if session else None,
        "test_goal": session.test_goal if session else None,
        "session_status": session.status if session else None,
        "riasec_code": riasec_code,
        "target_profession_id": session.target_profession_id if session else None,
    }


class HistoryRepository:
    def _items_query(self, db: Session, user_id):
        # detail_session_id points at careerprofile_test_sessions only for the
        # Tes Profil Karier category; other categories get no session fields.
        on_session = and_(
            CareerProfileTestSession.id == KenaliDiriHistory.detail_session_id,
            KenaliDiriHistory.test_category_id == CAREER_PROFILE_CATEGORY_ID,
        )
        return (
            db.query(KenaliDiriHistory, CareerProfileTestSession, RIASECCode.riasec_code)
            .outerjoin(CareerProfileTestSession, on_session)
            .outerjoin(RIASECResult, RIASECResult.test_session_id == CareerProfileTestSession.id)
            .outerjoin(RIASECCode, RIASECCode.id == RIASECResult.riasec_code_id)
            .filter(KenaliDiriHistory.user_id == user_id)
        )

    def list_for_user(self, db: Session, user_id) -> list[dict]:
        """Riwayat milik user, terbaru dulu, dengan data sesi tes profil karier."""
        rows = self._items_query(db, user_id).order_by(KenaliDiriHistory.started_at.desc()).all()
        return [_history_item(*row) for row in rows]

    def get_for_user(self, db: Session, user_id, history_id: int) -> dict | None:
        """Satu riwayat; None bila tidak ada atau milik user lain."""
        row = self._items_query(db, user_id).filter(KenaliDiriHistory.id == history_id).first()
        return _history_item(*row) if row else None

    def get_by_user_id(self, db: Session, user_id):
        """Query history by user_id (UUID), sorted by started_at DESC"""
        try:
            return db.query(KenaliDiriHistory).filter(
                KenaliDiriHistory.user_id == str(user_id)
            ).order_by(KenaliDiriHistory.started_at.desc()).all()
        except Exception:
            # Kalau tabel belum ada / migrasi belum dijalankan
            return []

    def get_by_id(self, db: Session, id: int):
        """Query single history by ID"""
        try:
            return db.query(KenaliDiriHistory).filter(
                KenaliDiriHistory.id == id
            ).first()
        except Exception:
            return None

    def create(
            self,
            db: Session,
            user_id,
            category_id: int,
            detail_session_id: int
    ):
        """Create new history record"""
        history = KenaliDiriHistory(
            user_id=str(user_id),
            test_category_id=category_id,
            detail_session_id=detail_session_id,
            status="ongoing"
        )
        db.add(history)
        db.commit()
        db.refresh(history)
        return history

    def update_status(self, db: Session, id: int, status: str):
        """Update status"""
        history = self.get_by_id(db, id)
        if history:
            history.status = status
            db.commit()
            db.refresh(history)
        return history

    def complete(self, db: Session, id: int):
        """Mark as completed"""
        history = self.get_by_id(db, id)
        if history:
            history.status = "completed"
            history.completed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(history)
        return history
