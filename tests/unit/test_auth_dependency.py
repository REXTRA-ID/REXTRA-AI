"""get_current_user must trust only a valid Bearer JWT from the Golang backend."""
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.v1.dependencies.auth import get_current_user
from app.core.config import settings
from app.db.session import get_db
from tests.auth_helper import bearer_headers

KNOWN_USER = uuid.UUID("ef9cf8e8-46b1-4e91-89d0-40f6c824319e")


class _FakeUser:
    def __init__(self, user_id):
        self.id = user_id
        self.role = "USER"


class _FakeQuery:
    """Stands in for db.query(User).filter(User.id == x).first()."""

    def filter(self, condition):
        self._wanted = condition.right.value
        return self

    def first(self):
        return _FakeUser(self._wanted) if self._wanted == KNOWN_USER else None


class _FakeDB:
    def query(self, _model):
        return _FakeQuery()


def _client() -> TestClient:
    app = FastAPI()

    @app.get("/me")
    async def me(user=Depends(get_current_user)):
        return {"id": str(user.id)}

    app.dependency_overrides[get_db] = lambda: _FakeDB()
    return TestClient(app)


def _token(**claims) -> str:
    base = {"exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    return jwt.encode({**base, **claims}, settings.JWT_SECRET, algorithm="HS256")


def test_valid_access_token():
    res = _client().get("/me", headers=bearer_headers(str(KNOWN_USER)))
    assert res.status_code == 200
    assert res.json() == {"id": str(KNOWN_USER)}


def test_legacy_token_without_purpose_is_accepted():
    res = _client().get("/me", headers={"Authorization": f"Bearer {_token(user_id=str(KNOWN_USER))}"})
    assert res.status_code == 200


def test_x_user_id_header_alone_is_rejected():
    res = _client().get("/me", headers={"x-user-id": str(KNOWN_USER)})
    assert res.status_code == 401


def test_token_signed_with_other_secret_is_rejected():
    forged = jwt.encode(
        {"user_id": str(KNOWN_USER), "purpose": "access",
         "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        "not-the-secret", algorithm="HS256",
    )
    res = _client().get("/me", headers={"Authorization": f"Bearer {forged}"})
    assert res.status_code == 401


def test_expired_token_is_rejected():
    expired = _token(user_id=str(KNOWN_USER), purpose="access",
                     exp=datetime.now(timezone.utc) - timedelta(minutes=1))
    res = _client().get("/me", headers={"Authorization": f"Bearer {expired}"})
    assert res.status_code == 401


def test_token_without_exp_is_rejected():
    no_exp = jwt.encode({"user_id": str(KNOWN_USER), "purpose": "access"},
                        settings.JWT_SECRET, algorithm="HS256")
    res = _client().get("/me", headers={"Authorization": f"Bearer {no_exp}"})
    assert res.status_code == 401


def test_reset_password_token_is_rejected():
    res = _client().get("/me", headers=bearer_headers(str(KNOWN_USER), purpose="reset_password"))
    assert res.status_code == 401


def test_unknown_user_is_rejected():
    res = _client().get("/me", headers=bearer_headers(str(uuid.uuid4())))
    assert res.status_code == 401
