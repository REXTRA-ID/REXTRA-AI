"""Without REDIS_URL the generated texts live in Postgres, so an Ikigai test
keeps the same options and is not generated (and paid) again after a restart."""
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.models.ai_cache import AICache
from app.shared import cache


def test_values_survive_and_expire(engine, monkeypatch):
    AICache.__table__.create(engine, checkfirst=True)
    monkeypatch.setattr(cache, "redis_client", None)
    monkeypatch.setattr(cache.settings, "REDIS_URL", "")
    monkeypatch.setattr(cache, "SessionLocal", sessionmaker(bind=engine))

    assert cache.cache_get_raw("ikigai:content:a") is None
    assert cache.cache_set_raw("ikigai:content:a", '{"x": 1}', ttl=60)
    assert cache.cache_set_raw("ikigai:content:a", '{"x": 2}', ttl=60)
    assert cache.cache_get("ikigai:content:a") == {"x": 2}

    cache.cache_set_raw("old", "1", ttl=-1)
    assert cache.cache_get_raw("old") is None
    cache.cache_set_raw("new", "1", ttl=60)
    with engine.connect() as conn:
        keys = set(conn.execute(text("SELECT key FROM ai_cache")).scalars())
    assert keys == {"ikigai:content:a", "new"}

    assert cache.cache_delete("ikigai:content:a")
    assert cache.cache_get_raw("ikigai:content:a") is None


def test_redis_that_is_down_does_not_use_postgres(monkeypatch):
    """A configured Redis that fails skips the cache, as before."""
    monkeypatch.setattr(cache, "redis_client", None)
    monkeypatch.setattr(cache.settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setattr(cache, "SessionLocal", None)
    assert cache.cache_get_raw("k") is None
    assert cache.cache_set_raw("k", "v") is False
