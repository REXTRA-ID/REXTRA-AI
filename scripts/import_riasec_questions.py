"""Load the 72 RIASEC questions from data/riasec_questions.json.

riasec_questions.id must equal the JSON question_id (1-12 R, 13-24 I,
25-36 A, 37-48 S, 49-60 E, 61-72 C): sessions store these ids and scoring
derives each answer's type from them. Safe to run again.

Run: python scripts/import_riasec_questions.py
"""
import json
import os
import sys

from sqlalchemy import text

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import engine  # noqa: E402

DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "riasec_questions.json")

UPSERT = text(
    """
    INSERT INTO riasec_questions (id, question_id, riasec_type, question_text)
    VALUES (:id, :code, :type, :text)
    ON CONFLICT (id) DO UPDATE
       SET question_id = EXCLUDED.question_id,
           riasec_type = EXCLUDED.riasec_type,
           question_text = EXCLUDED.question_text
    """
)


def main() -> None:
    with open(DATA_FILE, encoding="utf-8") as f:
        questions = json.load(f)["questions"]
    if len(questions) != 72:
        sys.exit(f"expected 72 questions, found {len(questions)}")

    with engine.begin() as conn:
        for q in questions:
            conn.execute(
                UPSERT,
                {
                    "id": q["question_id"],
                    "code": q["code"],
                    "type": q["code"][0],
                    "text": q["question_text"],
                },
            )
        conn.execute(
            text("SELECT setval(pg_get_serial_sequence('riasec_questions', 'id'), 72)")
        )
    print(f"imported {len(questions)} RIASEC questions")


if __name__ == "__main__":
    main()
