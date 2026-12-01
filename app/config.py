from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EnvironmentName = Literal["development", "production", "test"]
AuthProviderName = Literal["local", "oidc", "azure"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_env: EnvironmentName = "development"
    app_base_url: str = "http://localhost:5173"
    api_base_url: str = "http://localhost:8000"
    auth_provider: AuthProviderName = "local"
    ad_enabled: bool = False
    azure_enabled: bool = False
    external_access_enabled: bool = False
    agents_enabled: bool = False
    agent_provider: Literal["", "ollama"] = ""
    agent_url: str = ""
    agent_model: str = ""
    agent_model_digest: str = ""
    agent_stage_timeout_seconds: int = Field(default=60, ge=10, le=300)

    # Training text inference settings (separate from vision)
    training_text_provider: Literal["", "ollama", "llama_cpp"] = ""
    training_text_url: str = ""
    training_text_model: str = ""
    training_text_model_digest: str = ""
    training_text_stage_timeout_seconds: int = Field(default=60, ge=10, le=300)
    training_text_generation_timeout_seconds: int = Field(default=300, ge=30, le=900)

    # llama.cpp optional inference provider settings (text role only). Declaring
    # provider="llama_cpp" is not enough on its own: llama_cpp_enabled must also be
    # true, so that an enabled compose overlay cannot change the live provider by
    # accident and a configured endpoint cannot be selected without intent
    # (ADR-OVF-003). Vision always stays on the Ollama agent settings.
    llama_cpp_enabled: bool = False
    llama_cpp_url: str = "http://llama-cpp:8080"
    llama_cpp_model: str = ""
    llama_cpp_model_digest: str = ""
    llama_cpp_stage_timeout_seconds: int = Field(default=60, ge=10, le=300)
    llama_cpp_generation_timeout_seconds: int = Field(default=300, ge=30, le=900)
    agent_generation_timeout_seconds: int = Field(default=300, ge=30, le=900)
    ad_domain: str = "ojuidc.olutech.systems"
    public_app_fqdn: str = "video.olutechsys.com"
    public_api_fqdn: str = "video-api.olutechsys.com"
    database_url: str = "postgresql+psycopg://forge:forge@localhost:5432/forge"
    redis_url: str = "redis://localhost:6379/0"
    artifact_root: str = "/artifacts"
    review_workflow_enabled: bool = True
    # Development-only separation-of-duties exception (ADR: AGENTS.md S9).
    # Off by default; ignored unless app_env is "development".
    dev_self_review_enabled: bool = False
    dev_self_review_projects: list[str] = Field(default_factory=list)
    comfyui_url: str = "http://comfyui:8188"
    comfyui_enabled: bool = False
    forge_openwebui_token: str = Field(default="")
    forge_chatgpt_token: str = Field(default="")
    db_password: str = ""

    # --- Speech synthesis (app/speech_providers.py) -----------------------
    # Local-first: eSpeak NG remains the explicit legacy default until an owner
    # provisions a neural model, so this upgrade changes no production render
    # on its own. Nothing here downloads a model or contacts a provider.
    tts_default_provider: str = Field(default="espeak_ng", max_length=32)
    tts_default_voice: str = Field(default="en-us", max_length=64)
    # Owner-provisioned local model directory (never fetched automatically).
    tts_kokoro_model_dir: str = ""
    tts_kokoro_repo_id: str = "hexgrad/Kokoro-82M"
    tts_kokoro_native_wpm: float = Field(default=165.0, gt=0, le=400)
    # Validation-only processes (the API) set this: synthesis happens on the
    # render worker, so readiness is decided by provisioning, not by a local
    # neural stack that this image deliberately does not carry.
    tts_kokoro_delegated: bool = False
    tts_chatterbox_model_dir: str = ""
    # Hosted provider: disabled by default and never a fallback.
    tts_elevenlabs_enabled: bool = False
    tts_elevenlabs_api_key: str = ""
    tts_elevenlabs_model: str = Field(default="eleven_multilingual_v2", max_length=64)
    tts_elevenlabs_base_url: str = "https://api.elevenlabs.io"
    tts_elevenlabs_region: str = ""
    # Separate, explicit consent for sending script text off-host. Required in
    # addition to the API key; absence means the adapter refuses to run.
    tts_elevenlabs_consent_token: str = ""
    tts_elevenlabs_monthly_char_budget: int = Field(default=10000, ge=0)
    tts_elevenlabs_consumed_chars: int = Field(default=0, ge=0)
    tts_elevenlabs_timeout_seconds: float = Field(default=60.0, gt=0, le=600)

    @field_validator("tts_default_provider")
    @classmethod
    def validate_tts_provider(cls, value: str) -> str:
        if value not in {"espeak_ng", "kokoro", "chatterbox", "elevenlabs"}:
            raise ValueError("must be a known speech provider")
        return value

    @field_validator("app_base_url", "api_base_url")
    @classmethod
    def validate_http_url(cls, value: str) -> str:
        if value.startswith(("http://", "https://")):
            return value.rstrip("/")
        raise ValueError("must be a valid absolute HTTP(S) URL")

    @field_validator("public_app_fqdn", "public_api_fqdn", "ad_domain")
    @classmethod
    def validate_hostnames(cls, value: str) -> str:
        host = value.strip()
        if not host or host.startswith(("http://", "https://")):
            raise ValueError("must be a hostname without a scheme")
        return host

    @classmethod
    def load(cls) -> Settings:
        values = {
            "app_env": os.getenv("APP_ENV", "development"),
            "app_base_url": os.getenv("APP_BASE_URL", "http://localhost:5173"),
            "api_base_url": os.getenv("API_BASE_URL", "http://localhost:8000"),
            "auth_provider": os.getenv("AUTH_PROVIDER", "local"),
            "ad_enabled": os.getenv("AD_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "azure_enabled": os.getenv("AZURE_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "external_access_enabled": os.getenv("EXTERNAL_ACCESS_ENABLED", "false").lower() in {"1", "true", "yes", "on"},

            "training_text_provider": os.getenv("TRAINING_TEXT_PROVIDER", ""),
            "training_text_url": os.getenv("TRAINING_TEXT_URL", ""),
            "training_text_model": os.getenv("TRAINING_TEXT_MODEL", ""),
            "training_text_model_digest": os.getenv("TRAINING_TEXT_MODEL_DIGEST", ""),
            "training_text_stage_timeout_seconds": int(os.getenv("TRAINING_TEXT_STAGE_TIMEOUT_SECONDS", "60")),
            "training_text_generation_timeout_seconds": int(
                os.getenv("TRAINING_TEXT_GENERATION_TIMEOUT_SECONDS", "300")
            ),
            "llama_cpp_enabled": os.getenv("LLAMA_CPP_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "llama_cpp_url": os.getenv("LLAMA_CPP_URL", "http://llama-cpp:8080"),
            "llama_cpp_model": os.getenv("LLAMA_CPP_MODEL", ""),
            "llama_cpp_model_digest": os.getenv("LLAMA_CPP_MODEL_DIGEST", ""),
            "llama_cpp_stage_timeout_seconds": int(os.getenv("LLAMA_CPP_STAGE_TIMEOUT_SECONDS", "60")),
            "llama_cpp_generation_timeout_seconds": int(
                os.getenv("LLAMA_CPP_GENERATION_TIMEOUT_SECONDS", "300")
            ),
            "agents_enabled": os.getenv("AGENTS_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "agent_provider": os.getenv("AGENT_PROVIDER", ""),
            "agent_url": os.getenv("AGENT_URL", ""),
            "agent_model": os.getenv("AGENT_MODEL", ""),
            "agent_model_digest": os.getenv("AGENT_MODEL_DIGEST", ""),
            "agent_stage_timeout_seconds": int(os.getenv("AGENT_STAGE_TIMEOUT_SECONDS", "60")),
            "agent_generation_timeout_seconds": int(
                os.getenv("AGENT_GENERATION_TIMEOUT_SECONDS", "300")
            ),
            "ad_domain": os.getenv("AD_DOMAIN", "ojuidc.olutech.systems"),
            "public_app_fqdn": os.getenv("PUBLIC_APP_FQDN", "video.olutechsys.com"),
            "public_api_fqdn": os.getenv("PUBLIC_API_FQDN", "video-api.olutechsys.com"),
            "database_url": os.getenv("DATABASE_URL", "postgresql+psycopg://forge:forge@localhost:5432/forge"),
            "redis_url": os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            "artifact_root": os.getenv("ARTIFACT_ROOT", "/artifacts"),
            "review_workflow_enabled": os.getenv("REVIEW_WORKFLOW_ENABLED", "true").lower() in {"1", "true", "yes", "on"},
            "dev_self_review_enabled": os.getenv("DEV_SELF_REVIEW_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "dev_self_review_projects": [
                value.strip() for value in os.getenv("DEV_SELF_REVIEW_PROJECTS", "").split(",")
                if value.strip()
            ],
            "comfyui_url": os.getenv("COMFYUI_URL", "http://comfyui:8188"),
            "comfyui_enabled": os.getenv("COMFYUI_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "forge_openwebui_token": os.getenv("FORGE_OPENWEBUI_TOKEN", ""),
            "forge_chatgpt_token": os.getenv("FORGE_CHATGPT_TOKEN", ""),
            "db_password": os.getenv("DB_PASSWORD", ""),
            "tts_default_provider": os.getenv("TTS_DEFAULT_PROVIDER", "espeak_ng"),
            "tts_default_voice": os.getenv("TTS_DEFAULT_VOICE", "en-us"),
            "tts_kokoro_model_dir": os.getenv("TTS_KOKORO_MODEL_DIR", ""),
            "tts_kokoro_repo_id": os.getenv("TTS_KOKORO_REPO_ID", "hexgrad/Kokoro-82M"),
            "tts_kokoro_native_wpm": float(os.getenv("TTS_KOKORO_NATIVE_WPM", "165")),
            "tts_kokoro_delegated": os.getenv("TTS_KOKORO_DELEGATED", "false").lower()
            in {"1", "true", "yes", "on"},
            "tts_chatterbox_model_dir": os.getenv("TTS_CHATTERBOX_MODEL_DIR", ""),
            "tts_elevenlabs_enabled": os.getenv("TTS_ELEVENLABS_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
            "tts_elevenlabs_api_key": os.getenv("TTS_ELEVENLABS_API_KEY", ""),
            "tts_elevenlabs_model": os.getenv("TTS_ELEVENLABS_MODEL", "eleven_multilingual_v2"),
            "tts_elevenlabs_base_url": os.getenv("TTS_ELEVENLABS_BASE_URL", "https://api.elevenlabs.io"),
            "tts_elevenlabs_region": os.getenv("TTS_ELEVENLABS_REGION", ""),
            "tts_elevenlabs_consent_token": os.getenv("TTS_ELEVENLABS_CONSENT_TOKEN", ""),
            "tts_elevenlabs_monthly_char_budget": int(os.getenv("TTS_ELEVENLABS_MONTHLY_CHAR_BUDGET", "10000")),
            "tts_elevenlabs_consumed_chars": int(os.getenv("TTS_ELEVENLABS_CONSUMED_CHARS", "0")),
            "tts_elevenlabs_timeout_seconds": float(os.getenv("TTS_ELEVENLABS_TIMEOUT_SECONDS", "60")),
        }
        settings = cls.model_validate(values)
        if settings.app_env == "production":
            if not settings.database_url:
                raise ValueError("DATABASE_URL is required in production")
            if not settings.redis_url:
                raise ValueError("REDIS_URL is required in production")
            if not settings.db_password:
                raise ValueError("DB_PASSWORD is required in production")
        return settings


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings.load()
    return _settings
