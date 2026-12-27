import os
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

class Settings(BaseModel):
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./delivery_rescue.db")
    tms_base_url: str = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    tms_api_key: str = os.getenv("TMS_API_KEY", "")
    request_timeout: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "15"))
    enable_eval: bool = os.getenv("ENABLE_EVAL_ENDPOINTS", "false").lower() == "true"
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:5173")
    poll_interval: int = int(os.getenv("POLL_INTERVAL_SECONDS", "0"))
    reminder_delay_minutes: int = int(os.getenv("REMINDER_DELAY_MINUTES", "10"))
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

settings = Settings()
