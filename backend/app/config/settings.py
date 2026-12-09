from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List
import os


class Settings(BaseSettings):
    # Application Settings
    APP_NAME: str = "DUET Electrical GIS API"
    APP_ENV: str
    DEBUG: bool
    HOST: str
    PORT: int

    # PostgreSQL / PostGIS Settings
    DB_SCHEMA: str
    DATABASE_URL: str

    # CORS Settings
    CORS_ORIGINS: List[str]

    # GeoServer Settings
    GEOSERVER_URL: str
    GEOSERVER_WORKSPACE: str
    GEOSERVER_WMS_URL: str
    GEOSERVER_ADMIN_USER: str
    GEOSERVER_ADMIN_PASSWORD: str

    model_config = SettingsConfigDict(
        env_file=os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DEBUG", mode="before")
    @classmethod
    def normalize_debug(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().lower() == "release":
            return False
        return value


settings = Settings()
