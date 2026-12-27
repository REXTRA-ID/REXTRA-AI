"""Create the tables only the AI service defines.

The Golang backend owns and AutoMigrates most Kenali Diri tables. This
creates whatever the SQLAlchemy models define that does not exist yet and
leaves existing tables untouched (checkfirst).

Run: python -m scripts.create_missing_tables
"""
import importlib
import pkgutil

from sqlalchemy import inspect, text

import app
from app.db.base import Base
from app.db.session import engine


def _import_all_models() -> None:
    for mod in pkgutil.walk_packages(app.__path__, "app."):
        if ".models" in mod.name or mod.name.endswith("_model"):
            importlib.import_module(mod.name)


# Enum types the models declare with create_type=False (Alembic creates them).
ENUM_TYPES = {
    "match_category_enum": ("HIGH", "MEDIUM", "LOW"),
}


def _ensure_enum_types() -> None:
    with engine.begin() as conn:
        for name, values in ENUM_TYPES.items():
            exists = conn.execute(
                text("SELECT 1 FROM pg_type WHERE typname = :n"), {"n": name}
            ).first()
            if not exists:
                labels = ", ".join(f"'{v}'" for v in values)
                conn.execute(text(f"CREATE TYPE {name} AS ENUM ({labels})"))


def main() -> None:
    _import_all_models()
    _ensure_enum_types()
    before = set(inspect(engine).get_table_names())
    Base.metadata.create_all(bind=engine, checkfirst=True)
    created = sorted(set(inspect(engine).get_table_names()) - before)
    print("created:", ", ".join(created) or "(none)")


if __name__ == "__main__":
    main()
