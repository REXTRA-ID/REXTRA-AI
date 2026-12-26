from pydantic import BaseModel, ConfigDict
from datetime import datetime
from app.api.v1.master_data.schemas.category import CategoryResponse


class HistoryResponse(BaseModel):
    id: int
    test_category: CategoryResponse
    status: str                         # ongoing / completed / abandoned
    started_at: datetime
    completed_at: datetime | None = None
    # Hanya untuk Tes Profil Karier (null untuk kategori lain)
    session_token: str | None = None
    test_goal: str | None = None        # RECOMMENDATION / FIT_CHECK
    session_status: str | None = None   # riasec_ongoing ... completed / cancelled
    riasec_code: str | None = None      # terisi setelah RIASEC selesai
    target_profession_id: int | None = None

    model_config = ConfigDict(from_attributes=True)
