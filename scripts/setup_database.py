"""Prepare the AI part of a database after the Go backend's --migrate --seeder.

Creates the AI-owned tables, loads the 72 RIASEC questions and, only while
there are no professions yet, the profession catalogue of
data/professions.json. Safe to run again: it never changes existing
professions.

Run: python -m scripts.setup_database
"""
import json
import sys
from pathlib import Path

from sqlalchemy import MetaData, Table, insert, text

from app.db.session import engine
from scripts import create_missing_tables, import_riasec_questions

DATA_FILE = Path(__file__).parent.parent / "data" / "professions.json"
# Parents before the tables that point to them.
TABLES = (
    "skills", "tools", "professions", "profession_activities", "profession_skill_rels",
    "profession_tool_rels", "profession_career_paths", "profession_market_insights",
)


def load_professions(engine) -> int:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    with engine.begin() as conn:
        # Two runs at once must not both see an empty table.
        conn.execute(text("LOCK TABLE professions IN SHARE ROW EXCLUSIVE MODE"))
        if conn.execute(text("SELECT EXISTS (SELECT 1 FROM professions)")).scalar():
            return 0
        now = conn.execute(text("SELECT now()")).scalar()
        for name in TABLES:
            table = Table(name, MetaData(), autoload_with=conn, resolve_fks=False)
            stamps = {c: now for c in ("created_at", "updated_at") if c in table.c}
            rows = [{**row, **stamps} for row in data[name]]
            if rows:
                conn.execute(insert(table), rows)
            if "id" in table.c:
                conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), "
                    f"(SELECT coalesce(max(id), 1) FROM {name}))"
                ))
    return len(data["professions"])


def require_backend_data(engine) -> None:
    """Stop unless the Go backend finished: its last seeder fills this table.

    create_missing_tables would otherwise create Go's tables in its own shape.
    """
    with engine.connect() as conn:
        found = conn.execute(text("SELECT to_regclass('profession_sub_categories')")).scalar()
        if found and conn.execute(text("SELECT EXISTS (SELECT 1 FROM profession_sub_categories)")).scalar():
            return
    sys.exit("the backend has not prepared this database yet")


def main() -> None:
    require_backend_data(engine)
    create_missing_tables.main()
    import_riasec_questions.main()
    print(f"loaded {load_professions(engine)} professions")


if __name__ == "__main__":
    main()
