from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LENS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://lens:lens@localhost:5434/lens"
    # "project:key,project2:key2". Each key may only write to its own project.
    ingest_keys: str = ""
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "dist"
    max_body_mb: int = 10

    def keys(self) -> dict[str, str]:
        pairs = [p.split(":", 1) for p in self.ingest_keys.split(",") if ":" in p]
        return {key.strip(): project.strip() for project, key in pairs}


@lru_cache
def settings() -> Settings:
    return Settings()
