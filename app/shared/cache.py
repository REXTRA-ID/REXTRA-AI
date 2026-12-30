import json
import logging
import redis
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.db.models.ai_cache import AICache
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

# ── Inisialisasi client ───────────────────────────────────────────────────────
# redis_client bisa bernilai None jika koneksi gagal saat startup.
# Semua fungsi di bawah sudah menangani kasus None ini.
redis_client = None
try:
    if settings.REDIS_URL:
        redis_client = redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,    # Gagal cepat jika Redis tidak bisa dicapai
            socket_timeout=2,
        )
        # Ping untuk validasi koneksi awal
        redis_client.ping()
except Exception as e:
    logger.warning(f"Redis tidak tersedia saat startup: {e}. Cache akan di-skip.")
    redis_client = None


# ── Tanpa Redis: tabel ai_cache di Postgres ───────────────────────────────────
# Isi tes Ikigai harus tetap sama selama tes dan tidak dibuat (dan dibayar) dua
# kali, walaupun layanan ini dimatikan dan dinyalakan lagi di tengahnya.

def _db_get(key: str) -> Optional[str]:
    with SessionLocal() as db:
        row = db.get(AICache, key)
        return row.value if row and row.expires_at > datetime.now(timezone.utc) else None


def _db_set(key: str, value: str, ttl: int) -> None:
    now = datetime.now(timezone.utc)
    row = {"value": value, "expires_at": now + timedelta(seconds=ttl)}
    with SessionLocal.begin() as db:
        db.execute(delete(AICache).where(AICache.expires_at < now))
        db.execute(insert(AICache).values(key=key, **row).on_conflict_do_update(index_elements=["key"], set_=row))


def _db_delete(key: str) -> None:
    with SessionLocal.begin() as db:
        db.execute(delete(AICache).where(AICache.key == key))


# ── Fungsi helper publik ──────────────────────────────────────────────────────

def cache_get(key: str) -> Optional[dict]:
    """
    Ambil value dari Redis dan parse sebagai dict.
    Return None jika Redis down, key tidak ada, atau value bukan JSON valid.
    """
    raw = cache_get_raw(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def cache_set(key: str, value: dict, ttl: int = 3600) -> bool:
    """
    Simpan dict ke Redis sebagai JSON string dengan TTL.
    Return True jika berhasil, False jika Redis down atau error.
    """
    try:
        serialized = json.dumps(value)
    except (TypeError, ValueError) as e:
        logger.warning(f"cache_set: gagal serialize value untuk key '{key}': {e}")
        return False
    return cache_set_raw(key, serialized, ttl=ttl)


def cache_get_raw(key: str) -> Optional[str]:
    """
    Ambil value mentah (string) dari Redis.
    Return None jika Redis down atau key tidak ada.
    Digunakan oleh ikigai_service yang menyimpan JSON string langsung.
    """
    if redis_client is None and settings.REDIS_URL:
        return None
    try:
        return redis_client.get(key) if redis_client else _db_get(key)
    except Exception as e:
        logger.warning(f"cache_get_raw: Redis error untuk key '{key}': {e}")
        return None


def cache_set_raw(key: str, value: str, ttl: int = 3600) -> bool:
    """
    Simpan string mentah ke Redis dengan TTL.
    Return True jika berhasil, False jika Redis down atau error.
    """
    if redis_client is None and settings.REDIS_URL:
        return False
    try:
        redis_client.setex(key, ttl, value) if redis_client else _db_set(key, value, ttl)
        return True
    except Exception as e:
        logger.warning(f"cache_set_raw: Redis error untuk key '{key}': {e}")
        return False


def cache_delete(key: str) -> bool:
    """
    Hapus key dari Redis.
    Return True jika berhasil, False jika Redis down atau error.
    """
    if redis_client is None and settings.REDIS_URL:
        return False
    try:
        redis_client.delete(key) if redis_client else _db_delete(key)
        return True
    except Exception as e:
        logger.warning(f"cache_delete: Redis error untuk key '{key}': {e}")
        return False
