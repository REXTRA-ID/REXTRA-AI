"""Question ids 1-72 map to RIASEC types in blocks of 12 (see riasec_questions)."""
RIASEC_ORDER = "RIASEC"
QUESTIONS_PER_TYPE = 12


def riasec_type_for(question_number: int) -> str:
    if not 1 <= question_number <= QUESTIONS_PER_TYPE * len(RIASEC_ORDER):
        raise ValueError(f"Nomor soal RIASEC di luar rentang 1-72: {question_number}")
    return RIASEC_ORDER[(question_number - 1) // QUESTIONS_PER_TYPE]
