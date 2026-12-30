"""Generated texts kept when there is no Redis (scripts/create_missing_tables)."""
from sqlalchemy import Column, DateTime, String, Text

from app.db.base import Base


class AICache(Base):
    __tablename__ = "ai_cache"

    key = Column(String(255), primary_key=True)
    value = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
