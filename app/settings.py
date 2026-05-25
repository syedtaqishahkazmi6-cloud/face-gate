"""settings.py — App configuration loaded from .env"""
from __future__ import annotations
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Face Gate Access"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    SECRET_KEY: str = "change-this-secret"

    # Camera
    CAMERA_SOURCE: str = "0"
    CAMERA_AUTO_START: bool = True
    FRAME_WIDTH: int = 960
    FRAME_HEIGHT: int = 540
    DETECT_EVERY_N_FRAMES: int = 5
    CAMERA_RECOGNITION_MODE: str = "manual"  # manual | realtime

    # Recognition
    RECOGNITION_BACKEND: str = "deepface"
    DEEPFACE_MODEL: str = "FaceNet512"
    DEEPFACE_DETECTOR: str = "retinaface"
    DEEPFACE_DISTANCE_METRIC: str = "cosine"
    DEEPFACE_THRESHOLD: float = 0.30

    SFACE_MATCH_THRESHOLD: float = 0.363
    SFACE_DETECTION_SCORE_THRESHOLD: float = 0.9
    LBPH_CONFIDENCE_THRESHOLD: float = 70.0

    MIN_RECOGNITION_CONFIDENCE: float = 0.70
    CONFIRMATION_HITS: int = 3
    SESSION_EXPIRY_SECONDS: int = 45
    REQUIRE_PERSON_PIN: bool = True

    # Anti-spoofing
    ANTI_SPOOFING_ENABLED: bool = False
    ANTI_SPOOFING_THRESHOLD: float = 0.5

    # Relay
    RELAY_MODE: str = "mock"  # mock | esp32
    ESP32_BASE_URL: str = "http://192.168.1.50"
    ESP32_TOKEN: str = "change-this-relay-token"
    UNLOCK_SECONDS: int = 3

    # Admin
    ADMIN_TOKEN: str = "change-this-admin-token"

    # Firebase
    FIREBASE_CREDENTIALS_JSON: str = ""
    FIREBASE_STORAGE_BUCKET: str = ""

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    @property
    def base_dir(self) -> Path:
        return Path(__file__).resolve().parent.parent

    @property
    def enrolled_dir(self) -> Path:
        return self.base_dir / "data" / "enrolled_people"

    @property
    def access_logs_path(self) -> Path:
        return self.base_dir / "data" / "access_logs.jsonl"

    @property
    def models_dir(self) -> Path:
        return self.base_dir / "models"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def camera_source(self):
        src = self.CAMERA_SOURCE
        try:
            return int(src)
        except ValueError:
            return src


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
