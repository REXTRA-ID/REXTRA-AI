"""Builds a CV draft from the user's own activity text (spec 8.1-8.3)."""
import json
import re
import time
from typing import Callable

import structlog
from fastapi import HTTPException, status

from app.api.v1.features.cv.llm import LLM, LLMError
from app.api.v1.features.cv.numbers import unsupported_numbers
from app.api.v1.features.cv.schemas import (
    CVActivityIn,
    CVDraftItem,
    CVDraftRequest,
    CVDraftResponse,
    CVEducationIn,
    CVQuestion,
)
from app.api.v1.features.cv.wording import SUMMARY_WORDS, new_words

logger = structlog.get_logger()

# The Go backend waits 120 s for this service; stay well inside it.
TOTAL_BUDGET_SECONDS = 100.0
ATTEMPT_TIMEOUT_SECONDS = 70.0
MIN_RETRY_SECONDS = 20.0
MAX_BULLETS = 4
MAX_BULLET_CHARS = 300
MAX_QUESTIONS = 10

SYSTEM_PROMPT = """You write CV content for Indonesian students and fresh graduates applying for a job.
Use ONLY the facts in the user's data. Return one JSON object, nothing else:
{"summary": string, "items": [{"id": string, "relevant": boolean, "bullets": [string]}], "questions": [{"id": string, "question": string}]}

Rules:
- Write "summary" and every bullet in {language}. Write every "question" in Indonesian.
- One item per activity id from the input, same ids, no new ids.
- 1 to 3 bullets per activity: one bullet per fact the user wrote. Fewer bullets are better than a bullet that adds anything. Each bullet starts with an active past-tense verb, says the action, and the result and the method or tool when the user wrote them, and has at most 25 words. No first person, no name.
- Never split one sentence of the user into two bullets. Never leave out a result: a rank, a grade, a finalist place, or a number of users or participants.
- The person did what the verb says. When the text says what happened to the work, join it to the work: "Membuat aplikasi kasir Android yang dipakai 5 warung" / "Built an Android cashier app used by 5 food stalls". Not "Membuat aplikasi yang digunakan ..." as a second bullet, not "App used by ...", and not a verb for something the user did not do, such as "Reported that ...".
- Write natural, professional CV language, as an experienced recruiter would edit it. Do not translate or copy a stiff sentence word by word.
- Do not add qualities, purposes, techniques, or effects the user did not write: no "real-time", "automated", "efficient", "strategic", "comprehensive", "successfully", no method names, no "to support ..." or "to understand ..." unless the text says so.
- Numbers: use a number only if it appears in THAT activity's own text. Never estimate, round up, or add "+". Write numbers as digits.
- If an activity has no measurable result, do not invent one: write the bullets without numbers and add a question asking for the result (for example the number of participants or users).
- Do not add skills, tools, employers, titles, or achievements the user did not write.
- "relevant" is true when the activity shows skills useful for the target position.
- "summary": 2 to 4 sentences: the target position, the study program and level, the 1 or 2 strongest pieces of evidence from the activities, and the career direction. It is the text at the top of the CV: write it as phrases without a subject (no "I", no "you", no "saya", no "Anda"), and never a comment about the user's evidence or data (not "Bukti terkuat ...", not "strongest evidence", not "Arah karier ..."). Use id "summary" for a question about the summary.
- The summary states facts and lets the reader judge. Name what was done, with its number or tool, and stop there: no praise or skill level ("strong background", "expertise", "impactful", "berpengalaman luas", "ahli"), no purpose or benefit ("untuk mendukung pengambilan keputusan"), no kind of tool or field the user did not name.
- Education "ongoing": true means the user is still studying. Call them a student ("mahasiswa" / "student"; at level SMA/MA or SMK "siswa" / "high school student"), never "lulusan", "alumni", "fresh graduate", or "graduate". You may say when they expect to graduate (the "graduation" month). Only call the user a graduate when "ongoing" is false.
"""

ENGLISH_RULES = """- The user's data is Indonesian. Translate all of it, also study programs, degrees, and common words: "S1 Teknik Informatika" is "Bachelor's degree in Informatics" (or "Informatics undergraduate" for a student), "himpunan" is "student association". Keep only the names of companies, organizations, events, and tools.
- Write numbers the English way: "1.500 pelanggan" is "1,500 customers", "3,5 jam" is "3.5 hours".
"""


# Words that say the user has graduated (spec 8.2: no invented facts).
GRADUATE_WORDS = re.compile(
    r"\b(lulusan|alumni|alumnus|alumna|(telah|sudah)\s+lulus|fresh\s*graduate|graduated|graduate)\b(?!\s+(in|on|by)\s+\w+\s+\d{4})",
    re.IGNORECASE,
)
# A fact ends at ";" or a new line, or at ".", "!" or "?" before a capital
# letter or the end. "87.5%" and "dll. di" stay one fact.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
# The closing line of an Indonesian summary, about where the user wants to go.
CAREER_LINE = re.compile(
    r"\b(karier|karir|berkarier|berkarir|minat|berminat|tertarik|antusias|ingin|siap)\b"
    r"|^(fokus|berfokus|berorientasi|berkomitmen|bertujuan|berharap|bersemangat|mengarah|menuju)\b",
    re.IGNORECASE,
)
CAREER_WORDS = " ".join([*SUMMARY_WORDS, "fokus", "orientasi", "komitmen", "tujuan", "arah", "kembang"])
FACT_END = re.compile(r";|\n+|[.!?](?=\s+[A-Z]|\s*$)")


def _facts(a: CVActivityIn) -> int:
    parts = FACT_END.split(f"{a.activities}\n{a.outcomes}")
    return sum(1 for p in parts if re.search(r"\w", p))


def still_studying(education: list[CVEducationIn]) -> bool:
    known = [e.ongoing for e in education if e.ongoing is not None]
    return bool(known) and all(known)


def _activity_source(a: CVActivityIn) -> str:
    return " ".join([a.name, a.role, a.organization, a.category, a.start, a.end, a.activities, a.outcomes])


def build_messages(req: CVDraftRequest) -> list[dict]:
    language = "Indonesian" if req.language == "id" else "English"
    data = {
        "target_position": req.target_position,
        "education": [e.model_dump() for e in req.education],
        "activities": [a.model_dump() for a in req.activities],
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT.replace("{language}", language)
         + (ENGLISH_RULES if req.language == "en" else "")},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]


def clean_text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value).strip().lstrip("-•*·– ").strip()
    if not text or len(text) > limit:
        return None
    return text


def parse_object(content: str, list_key: str) -> dict:
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fenced:
        text = fenced.group(1)
    parsed = json.loads(text)
    if not isinstance(parsed, dict) or not isinstance(parsed.get(list_key), list):
        raise ValueError(f"missing {list_key}")
    return parsed


def _parse(content: str) -> dict:
    return parse_object(content, "items")


def _within_cap(bullets: list[str], cap: int) -> list[str]:
    """At most `cap` bullets, in order; those without a number go first, from the end."""
    extra = len(bullets) - cap
    for i in range(len(bullets) - 1, -1, -1):
        if extra > 0 and not re.search(r"\d", bullets[i]):
            bullets, extra = bullets[:i] + bullets[i + 1:], extra - 1
    return bullets[:cap]


# "12.000" in the user's Indonesian text; in English that reads as twelve.
_THOUSANDS = re.compile(r"(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3})+(?![.,]?\d)")


def english_numbers(text: str, source: str) -> str:
    return _THOUSANDS.sub(lambda m: m[0].replace(".", ",") if m[0] in source else m[0], text)


def check_draft(req: CVDraftRequest, parsed: dict, usage: dict) -> CVDraftResponse:
    by_id = {a.id: a for a in req.activities}
    seen: dict[str, CVDraftItem] = {}
    rejected = 0
    for raw in parsed.get("items", []):
        if not isinstance(raw, dict) or raw.get("id") not in by_id or raw["id"] in seen:
            continue
        source = _activity_source(by_id[raw["id"]])
        bullets: list[str] = []
        for b in raw.get("bullets") or []:
            text = clean_text(b, MAX_BULLET_CHARS)
            if text is None:
                continue
            if unsupported_numbers(text, source):
                rejected += 1
                continue
            bullets.append(english_numbers(text, source) if req.language == "en" else text)
        # One bullet per written fact; extra bullets are padding.
        cap = min(MAX_BULLETS, max(1, _facts(by_id[raw["id"]])))
        seen[raw["id"]] = CVDraftItem(id=raw["id"], relevant=raw.get("relevant") is True, bullets=_within_cap(bullets, cap))
    items = [seen.get(a.id) or CVDraftItem(id=a.id, relevant=False, bullets=[]) for a in req.activities]

    all_source = " ".join(
        [req.target_position]
        + [f"{e.level} {e.program} {e.graduation}" for e in req.education]
        + [_activity_source(a) for a in req.activities]
    )
    summary = clean_text(parsed.get("summary"), 1200) or ""
    if req.language == "en":
        summary = english_numbers(summary, all_source)
    # Remove only the sentences with an invented number or a graduate claim
    # for a current student; keep the rest if it still reads as a summary.
    studying = still_studying(req.education)
    sentences = [x for x in SENTENCE_END.split(summary) if x.strip()]
    # A career line that adds something goes alone, and what is left may then
    # be one sentence.
    least = 2
    if (req.language == "id" and len(sentences) > 1 and CAREER_LINE.search(sentences[-1])
            and new_words(sentences[-1], f"{all_source} {CAREER_WORDS}")):
        sentences.pop()
        least = 1
        summary = " ".join(sentences)
    kept = [x for x in sentences
            if not unsupported_numbers(x, all_source) and not (studying and GRADUATE_WORDS.search(x))]
    summary_dropped = False
    if len(kept) < len(sentences):
        summary = " ".join(kept) if len(kept) >= least else ""
        summary_dropped = summary == ""

    questions: list[CVQuestion] = []
    for q in parsed.get("questions") or []:
        if not isinstance(q, dict) or (q.get("id") not in by_id and q.get("id") != "summary"):
            continue
        text = clean_text(q.get("question"), MAX_BULLET_CHARS)
        if text:
            questions.append(CVQuestion(id=q["id"], question=text))
    if summary_dropped:
        questions.insert(0, CVQuestion(
            id="summary",
            question="Ringkasan dari AI tidak dipakai karena memuat hal yang tidak ada di datamu. Tulis 2–3 kalimat tentang dirimu.",
        ))
    return CVDraftResponse(
        summary=summary, items=items, questions=questions[:MAX_QUESTIONS],
        rejected_bullets=rejected, usage=usage,
    )


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={"error": "cv_ai_unavailable", "message": "Draf CV belum bisa dibuat. Coba lagi sebentar."},
    )


async def ask_json(
    messages: list[dict], llm: LLM, parse: Callable[[str], dict], event: str, clock: Callable[[], float],
) -> tuple[dict, dict] | None:
    """The model's parsed answer and usage, or None after two failed attempts."""
    deadline = clock() + TOTAL_BUDGET_SECONDS
    for attempt in (1, 2):
        remaining = deadline - clock()
        if attempt > 1 and remaining < MIN_RETRY_SECONDS:
            break
        started = clock()
        try:
            result = await llm(messages, min(ATTEMPT_TIMEOUT_SECONDS, remaining))
        except LLMError:
            continue
        logger.info(
            event, attempt=attempt, finish_reason=result.finish_reason,
            seconds=round(clock() - started, 1), usage=result.usage,
        )
        if result.finish_reason == "length":
            continue
        try:
            return parse(result.content), result.usage
        except (ValueError, json.JSONDecodeError):
            continue
    return None


async def draft_cv(req: CVDraftRequest, llm: LLM, clock: Callable[[], float] = time.monotonic) -> CVDraftResponse:
    answer = await ask_json(build_messages(req), llm, _parse, "cv_draft_llm_call", clock)
    if answer is None:
        raise _unavailable()
    return check_draft(req, *answer)
