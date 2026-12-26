"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")


class Config:
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    ALLOWED_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    ]
    FLASK_ENV: str = os.getenv("FLASK_ENV", "development")
    PORT: int = int(os.getenv("PORT", "5001"))
    MAX_CONTENT_LENGTH: int = 6 * 1024 * 1024
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    CRON_SECRET: str = os.getenv("CRON_SECRET", "").strip()

    # EDSI v1.2-recall-calibrated (Phase 2.6): recall-protecting
    # protocol, selection on train 2022-2024 only vs DGHS admissions;
    # see validation/README.md. Same weights/window as v1.1, HIGH
    # threshold lowered 85 -> 70 to protect alert recall.
    # v1.0 was rain .4375/temp .3125/RH .25, 21d window, tiers 30/55/75;
    # v1.1 (never deployed) tiers were 60/85/95.
    ENV_WEIGHT_RAINFALL: float = 0.5000
    ENV_WEIGHT_TEMPERATURE: float = 0.2500
    ENV_WEIGHT_HUMIDITY: float = 0.2500
    RAINFALL_LAG_DAYS: int = 28
    MODEL_VERSION: str = "v1.2-recall-calibrated"
