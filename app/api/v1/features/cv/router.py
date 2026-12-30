import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.api.v1.features.cv.activity import review_activity
from app.api.v1.features.cv.job import read_job
from app.api.v1.features.cv.llm import LLM, get_llm
from app.api.v1.features.cv.schemas import (
    ActivityReviewRequest,
    CVDraftRequest,
    CVDraftResponse,
    CVScoreRequest,
    CVScoreResponse,
    CVTailorRequest,
    CVTailorResponse,
    JobReadRequest,
    JobReadResponse,
)
from app.api.v1.features.cv.score import score_cv
from app.api.v1.features.cv.service import draft_cv
from app.api.v1.features.cv.tailor import tailor_cv
from app.core.config import settings

router = APIRouter(prefix="/cv", tags=["CV Generator"])


def require_internal_key(x_internal_key: str | None = Header(default=None)) -> None:
    """Only the Golang backend calls this route: it checks access and charges tokens."""
    expected = settings.CV_INTERNAL_KEY
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "CV Generator belum dikonfigurasi.")
    if not x_internal_key or not hmac.compare_digest(x_internal_key.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tidak diizinkan.")


@router.post("/draft", response_model=CVDraftResponse, dependencies=[Depends(require_internal_key)])
async def create_draft(req: CVDraftRequest, llm: LLM = Depends(get_llm)) -> CVDraftResponse:
    return await draft_cv(req, llm)


@router.post("/score", response_model=CVScoreResponse, dependencies=[Depends(require_internal_key)])
async def create_score(req: CVScoreRequest, llm: LLM = Depends(get_llm)) -> CVScoreResponse:
    return await score_cv(req, llm)


@router.post("/activity", response_model=CVScoreResponse, dependencies=[Depends(require_internal_key)])
async def create_activity_review(req: ActivityReviewRequest, llm: LLM = Depends(get_llm)) -> CVScoreResponse:
    return await review_activity(req, llm)


@router.post("/job", response_model=JobReadResponse, dependencies=[Depends(require_internal_key)])
async def create_job_reading(req: JobReadRequest, llm: LLM = Depends(get_llm)) -> JobReadResponse:
    return await read_job(req, llm)


@router.post("/tailor", response_model=CVTailorResponse, dependencies=[Depends(require_internal_key)])
async def create_tailored_version(req: CVTailorRequest, llm: LLM = Depends(get_llm)) -> CVTailorResponse:
    return await tailor_cv(req, llm)
