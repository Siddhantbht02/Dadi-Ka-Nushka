"""Runtime configuration loaded from Lambda environment variables."""

from dataclasses import dataclass
from functools import lru_cache
import os


@dataclass(frozen=True)
class Settings:
    media_bucket: str
    cloudfront_domain: str
    supabase_url: str
    supabase_service_role_key: str
    supabase_jwt_secret: str
    groq_api_key: str
    sarvam_api_key: str
    gemini_api_key: str
    openrouter_api_key: str
    model_stt_primary: str
    model_stt_fallback: str
    model_vision_grounding: str
    model_vision_grounding_fb: str
    model_text_cleanup: str
    model_vision_check_pan: str
    vlm_temperature: float


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load configuration once per warm Lambda container."""
    return Settings(
        media_bucket=os.environ.get("MEDIA_BUCKET", ""),
        cloudfront_domain=os.environ.get("CLOUDFRONT_DOMAIN", "").rstrip("/"),
        supabase_url=os.environ.get("SUPABASE_URL", "").rstrip("/"),
        supabase_service_role_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        supabase_jwt_secret=os.environ.get("SUPABASE_JWT_SECRET", ""),
        groq_api_key=os.environ.get("GROQ_API_KEY", ""),
        sarvam_api_key=os.environ.get("SARVAM_API_KEY", ""),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
        model_stt_primary=os.environ.get("MODEL_STT_PRIMARY", "whisper-large-v3"),
        model_stt_fallback=os.environ.get("MODEL_STT_FALLBACK", "saaras:v3"),
        model_vision_grounding=os.environ.get("MODEL_VISION_GROUNDING", "gemini-2.5-flash"),
        model_vision_grounding_fb=os.environ.get("MODEL_VISION_GROUNDING_FB", "gemini-3.5-flash-lite"),
        model_text_cleanup=os.environ.get("MODEL_TEXT_CLEANUP", "gemini-3.5-flash-lite"),
        model_vision_check_pan=os.environ.get("MODEL_VISION_CHECK_PAN", "gemini-2.5-flash"),
        vlm_temperature=float(os.environ.get("VLM_TEMPERATURE", "0.2")),
    )
