"""The users table belongs to the Go backend (internal/entity/user_entity.go).

Mapping a column it does not have makes every authenticated request fail
with UndefinedColumn, so the model must list exactly the Go entity's columns.
"""
from app.db.models.user import User

GO_USER_COLUMNS = {
    "id", "profile_image_url", "fullname", "email", "password",
    "is_verified", "phone_number", "role", "birth_date", "ai_consent_at",
}


def test_user_model_matches_go_users_table():
    assert {c.name for c in User.__table__.columns} == GO_USER_COLUMNS
