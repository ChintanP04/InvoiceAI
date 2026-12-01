from __future__ import annotations

import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]
IS_VERCEL = bool(os.environ.get("VERCEL"))
_DEFAULT_DATA_DIR = Path("/tmp") if IS_VERCEL else (PROJECT_ROOT / "data")
_DEFAULT_STORAGE_DIR = Path("/tmp/storage") if IS_VERCEL else (PROJECT_ROOT / "storage")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "InvoiceFlow AI"
    app_env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Storage & Database
    database_url: str = f"sqlite:///{(_DEFAULT_DATA_DIR / 'invoiceflow.db').as_posix()}"
    storage_dir: str = str(_DEFAULT_STORAGE_DIR)
    upload_max_mb: int = 15

    # LLM Provider
    llm_provider: str = "local_structured"  # local_structured | gemini | openai | openai_compatible
    llm_allow_local_fallback: bool = False
    llm_timeout_seconds: int = 45

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    # PDF / OCR
    ocr_min_text_chars: int = 80
    ocr_render_dpi: int = 220

    # Deterministic Business Rules
    amount_tolerance_percent: float = 2.0
    amount_tolerance_absolute: float = 50.0
    hard_reject_overage_percent: float = 25.0
    arithmetic_tolerance: float = 0.05
    line_item_price_tolerance_percent: float = 2.0
    min_extraction_confidence: float = 0.65
    allow_split_po_invoices: bool = True

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_storage_dir(self) -> Path:
        p = Path(self.storage_dir)
        if not p.is_absolute():
            p = (BACKEND_ROOT / p).resolve()
        return p

    @property
    def uploads_dir(self) -> Path:
        return self.resolved_storage_dir / "uploads"

    @property
    def samples_dir(self) -> Path:
        return self.resolved_storage_dir / "samples"

    def ensure_directories(self) -> None:
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.samples_dir.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            db_path = Path(self.database_url.replace("sqlite:///", "", 1))
            if not db_path.is_absolute():
                db_path = (BACKEND_ROOT / db_path).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
