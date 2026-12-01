from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.sample_generator import SAMPLE_SPECS
from app.schemas import HealthOut
from app.services.pdf_extractor import is_ocr_available

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthOut)
def health_check(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    ocr_ok, ocr_engine = is_ocr_available()
    provider = settings.llm_provider.lower()
    llm_configured = (
        provider == "local_structured"
        or (provider == "openai" and bool(settings.openai_api_key))
        or (provider == "gemini" and bool(settings.gemini_api_key))
        or (provider == "openai_compatible" and bool(settings.llm_base_url))
    )

    return HealthOut(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        database_ok=db_ok,
        ocr_available=ocr_ok,
        ocr_engine=ocr_engine,
        llm_provider=settings.llm_provider,
        llm_configured=llm_configured,
        sample_count=len(SAMPLE_SPECS),
    )
