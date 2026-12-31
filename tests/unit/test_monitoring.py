"""Error reports must not carry what users wrote."""
import json

import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport
from sqlalchemy.exc import IntegrityError

from app.core import monitoring
from app.main import app  # starts monitoring once, before the tests


class Outbox(Transport):
    def __init__(self):
        super().__init__()
        self.sent = []

    def capture_envelope(self, envelope):
        self.sent += [json.dumps(i.payload.json, default=str) for i in envelope.items]


@pytest.fixture
def outbox(monkeypatch):
    monkeypatch.setattr(monitoring.settings, "SENTRY_DSN", "https://kunci@uji.invalid/1")
    box = Outbox()
    assert monitoring.start_monitoring(transport=box)
    yield box
    sentry_sdk.get_global_scope().set_client(None)


def test_off_without_dsn(monkeypatch):
    monkeypatch.setattr(monitoring.settings, "SENTRY_DSN", None)
    assert monitoring.start_monitoring() is False
    monitoring.report(ValueError("x"))


def test_report_hides_personal_data(outbox):
    isi_cv = "Budi Santoso, anak desa"
    try:
        raise RuntimeError("gagal untuk budi@kampus.ac.id 081338874580")
    except RuntimeError as exc:
        monitoring.report(exc)
    monitoring.report(IntegrityError("INSERT", {"cv": isi_cv}, Exception("duplicate")))
    sentry_sdk.flush()

    assert len(outbox.sent) == 2
    everything = " ".join(outbox.sent)
    assert "RuntimeError" in everything and "IntegrityError" in everything
    assert "test_report_hides_personal_data" in everything  # where it happened
    for private in ("budi@", "0813388", "anak desa"):
        assert private not in everything


def test_unhandled_error_is_reported(outbox):
    @app.get("/uji-galat")
    def galat():
        raise RuntimeError("meledak")

    try:
        answer = TestClient(app, raise_server_exceptions=False).get("/uji-galat?email=budi@x.id")
    finally:
        app.router.routes.pop()
    sentry_sdk.flush()
    assert answer.status_code == 500
    assert len(outbox.sent) == 1
    assert "meledak" in outbox.sent[0] and "budi" not in outbox.sent[0]
