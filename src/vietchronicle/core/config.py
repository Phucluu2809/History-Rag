"""Centralized application configuration.

This module exposes a single global ``settings`` instance backed by
``pydantic-settings``. Values are loaded from environment variables and an
optional ``.env`` file at the workspace root.
"""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Adaptive Hierarchical RAG system.

    Attributes:
        gemini_api_key: Gemini API key used by Gemini-backed components.
        openai_api_key: OpenAI API key used by OpenAI-backed components.
        data_dir: Root data directory.
        raw_dir: Directory containing raw source assets.
        interim_dir: Directory containing structured source intermediates.
        knowledge_dir: Directory containing normalized historical knowledge.
        indexes_dir: Directory containing rebuildable serving indexes.
    """

    gemini_api_key: str = Field(default="", description="Gemini API key.")
    openai_api_key: str = Field(default="", description="OpenAI API key.")

    data_dir: Path = Field(default=Path("data"), description="Root data directory.")
    raw_dir: Path = Field(default=Path("data/raw"), description="Raw input directory.")
    interim_dir: Path = Field(default=Path("data/interim"), description="Structured source intermediates directory.")
    knowledge_dir: Path = Field(default=Path("data/knowledge"), description="Historical knowledge directory.")
    indexes_dir: Path = Field(default=Path("data/indexes"), description="Serving indexes directory.")
    review_dir: Path = Field(default=Path("data/review"), description="Human-review queue directory.")
    manifests_dir: Path = Field(default=Path("data/manifests"), description="Pipeline manifests directory.")

    # Legacy aliases kept during migration.
    parsed_dir: Path = Field(default=Path("data/interim"), description="Deprecated alias for interim_dir.")
    processed_dir: Path = Field(default=Path("data/knowledge"), description="Deprecated alias for knowledge_dir.")
    indices_dir: Path = Field(default=Path("data/indexes"), description="Deprecated alias for indexes_dir.")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()