"""What a server on the internet must not show."""
import os
import subprocess
import sys

CHECK = """
import logging
from fastapi.testclient import TestClient
from app.main import app

@app.get("/boom")
def boom():
    raise RuntimeError("host=db password=hunter2")

with TestClient(app, raise_server_exceptions=False) as c:
    for path in ("/docs", "/redoc", "/openapi.json", "/test-redis"):
        print(path, c.get(path).status_code)
    print("/health", c.get("/health").status_code)
    print("boom", c.get("/boom").text)
"""


def _run(env):
    base = {k: v for k, v in os.environ.items() if k not in ("REDIS_URL", "CELERY_BROKER_URL", "ENV")}
    base |= {"DATABASE_URL": "postgresql+psycopg2://someone:s3cret-pw@127.0.0.1:1/x", **env}
    done = subprocess.run([sys.executable, "-c", CHECK], env=base, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout, done.stdout + done.stderr


def test_production_starts_without_redis_and_hides_details():
    out, everything = _run({"ENV": "production"})
    for path in ("/docs", "/redoc", "/openapi.json", "/test-redis"):
        assert f"{path} 404" in out
    assert "/health 200" in out
    assert "hunter2" not in out
    assert "s3cret-pw" not in everything


def test_development_keeps_the_docs():
    out, everything = _run({"ENV": "development"})
    assert "/docs 200" in out
    assert "s3cret-pw" not in everything
