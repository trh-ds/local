from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment set by the shell (ARCHITECTURE.md section 8)."""

    model_config = SettingsConfigDict(env_prefix="ORVIX_")

    data_dir: Path
    # Shell passes 32 random bytes as hex; a short token is a setup bug, not a choice.
    token: str = Field(min_length=16, repr=False)
    log_level: str = "INFO"
    ollama_url: str = "http://127.0.0.1:11434"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "orvix.db"
