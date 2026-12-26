"""Rate limits count per user when the caller has a valid token, per IP otherwise."""
import uuid

from starlette.requests import Request

from app.core.rate_limit import rate_limit_key
from tests.auth_helper import bearer_headers


def _request(headers: dict) -> Request:
    return Request({
        "type": "http", "method": "GET", "path": "/",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": ("10.1.2.3", 1234),
    })


def test_valid_bearer_keys_by_user():
    uid = str(uuid.uuid4())
    assert rate_limit_key(_request(bearer_headers(uid))) == f"user:{uid}"


def test_no_header_keys_by_ip():
    assert rate_limit_key(_request({})) == "10.1.2.3"


def test_bad_token_keys_by_ip():
    assert rate_limit_key(_request({"Authorization": "Bearer nope"})) == "10.1.2.3"
