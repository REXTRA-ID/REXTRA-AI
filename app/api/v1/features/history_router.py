from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.db.models.user import User
from app.api.v1.dependencies.auth import get_current_user
from app.api.v1.features.history_repo import HistoryRepository
from app.api.v1.features.history_schema import HistoryResponse
from app.core.rate_limit import limiter

router = APIRouter(prefix="/history", tags=["History"])


@router.get("/", response_model=list[HistoryResponse])
@limiter.limit("30/minute")
async def list_history(
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    """Riwayat tes milik user pemilik token."""
    return HistoryRepository().list_for_user(db, current_user.id)


@router.get("/{history_id}", response_model=HistoryResponse)
@limiter.limit("30/minute")
async def get_history_detail(
        request: Request,
        history_id: int,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
):
    """Detail satu riwayat milik user pemilik token."""
    history = HistoryRepository().get_for_user(db, current_user.id, history_id)
    if not history:
        raise HTTPException(status_code=404, detail="History not found")
    return history
