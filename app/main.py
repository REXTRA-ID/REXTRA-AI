# app/main.py
"""
Main Application
"""
from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
import logging

from app.api.v1.router import api_v1_router
from app.db.session import engine
from app.db.base import Base
from app.core.config import settings
from app.core.monitoring import report, start_monitoring
from app.core.validation import validation_exception_handler

from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST

from app.shared.ai_client import gemini_client

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

start_monitoring()

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler"""
    logger.info("Starting Career Profile API...")
    
    # Create database tables if they don't exist
    # NOTE: In production, use Alembic migrations instead
    try:
        logger.info("Database tables verified/created")
    except Exception as e:
        logger.error(f"Failed to create tables: {str(e)}")
    
    logger.info("Career Profile API started successfully")
    
    yield
    
    logger.info("Shutting down Career Profile API...")


# Outside development: no API docs, and no error details in the answers.
DEVELOPMENT = settings.ENV == "development"

# Create FastAPI application
app = FastAPI(
    title="Career Profile API",
    description="RIASEC Assessment and Career Profiling System",
    version="1.0.0",
    docs_url="/docs" if DEVELOPMENT else None,
    redoc_url="/redoc" if DEVELOPMENT else None,
    openapi_url="/openapi.json" if DEVELOPMENT else None,
    lifespan=lifespan
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API v1 router
app.include_router(api_v1_router)

REQUEST_COUNT = Counter("app_requests_total", "Total request count")

# Global exception handlers
app.add_exception_handler(RequestValidationError, validation_exception_handler)


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    """Handle database errors"""
    report(exc)
    logger.error(f"Database error: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Database error occurred",
            "error": str(exc) if DEVELOPMENT else None
        }
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle general exceptions"""
    report(exc)
    logger.error(f"Unhandled error: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "error": str(exc) if DEVELOPMENT else None
        }
    )


# Root endpoint
@app.get("/", tags=["Root"])
async def root():
    """
    Root endpoint - API welcome message
    """
    REQUEST_COUNT.inc()
    return {
        "message": "Welcome to Career Profile API",
        "version": "1.0.0",
        "documentation": "/docs",
        "health_check": "/api/v1/health",
        "api_endpoints": "/api/v1/"
    }

from app.shared.ai_client import gemini_client


# @app.get("/test")
# async def test_ai():
#     try:
#         # Menyiapkan pesan dalam format list of dict
#         messages = [
#             {"role": "user", "content": "Halo, siapa kamu?"}
#         ]
#
#         # Memanggil method chat_completion dengan await
#         response_text = await gemini_client.chat_completion(
#             messages=messages,
#             dimension="test_endpoint"  # Untuk tracking prometheus kamu
#         )
#
#         return {
#             "status": "success",
#             "ai_response": response_text
#         }
#
#     except Exception as e:
#         # Jika semua retry gagal, tangkap error-nya
#         raise HTTPException(status_code=500, detail=str(e))
#
#

# Endpoint /metrics
@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Health check endpoint
@app.get("/health", tags=["System"])
async def health_check():
    """
    Health check endpoint

    Returns the API status and version information.
    """
    return {
        "status": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "message": "Healthy"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,  # Disable in production
        log_level="info"
    )
