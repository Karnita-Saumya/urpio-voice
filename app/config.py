"""Settings, read from environment variables (or a .env file in local dev)."""
from functools import lru_cache

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Sarvam
    sarvam_api_key: SecretStr
    male_voice_id: str
    female_voice_id: str

    # MongoDB
    mongodb_uri: SecretStr = Field(
        default=SecretStr("mongodb://localhost:27017"),
        validation_alias=AliasChoices("MONGO_DB_URI", "MONGODB_URI"))
    mongodb_db: str = "voice_clone"
    gridfs_bucket: str = "tts_audio"

    # Protects the API. Clients send it in the "X-API-Key" header.
    # If empty, the API is open (only OK for local testing).
    service_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("SERVICE_API_KEY", "API_KEY"))

    # Limits
    max_text_chars: int = 5000          # per request (split into 1000-char Sarvam calls)
    sarvam_timeout_seconds: float = 60.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
