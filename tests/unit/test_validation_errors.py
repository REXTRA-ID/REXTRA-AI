"""422 bodies must serialize even when a validator raised ValueError."""
import json

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from app.core.validation import validation_exception_handler


class Body(BaseModel):
    persona_type: str

    @field_validator("persona_type")
    @classmethod
    def check(cls, v):
        raise ValueError("persona_type 'PATHFINDER' tidak valid untuk FIT_CHECK")


def test_validator_error_is_422_with_readable_detail():
    app = FastAPI()
    app.add_exception_handler(RequestValidationError, validation_exception_handler)

    @app.post("/x")
    def x(body: Body):
        return {}

    res = TestClient(app).post("/x", json={"persona_type": "PATHFINDER"})

    assert res.status_code == 422
    detail = res.json()["detail"]
    assert detail == [{"loc": ["body", "persona_type"], "msg": "persona_type 'PATHFINDER' tidak valid untuk FIT_CHECK"}]
    json.dumps(res.json())
