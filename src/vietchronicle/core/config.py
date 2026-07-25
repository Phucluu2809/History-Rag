"""Central config for VietChronicle."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "VietChronicle"
    environment: str = "local"
    log_level: str = "INFO"

    gemini_api_key: str = Field(default="", repr=False)
    openai_api_key: str = Field(default="", repr=False)
    llm_provider: str = ""
    embedding_model: str = ""

    data_dir: Path = Path("data")
    raw_dir: Path = Path("data/raw")
    interim_dir: Path = Path("data/interim")
    knowledge_dir: Path = Path("data/knowledge")
    indexes_dir: Path = Path("data/indexes")
    review_dir: Path = Path("data/review")
    manifests_dir: Path = Path("data/manifests")
    pdf_dir: Path = Path("data/raw/documents")

    bm25_dir: Path = Path("data/indexes/bm25")
    lancedb_dir: Path = Path("data/indexes/lancedb")
    sqlite_path: Path = Path("data/indexes/history.sqlite")

    prompts_dir: Path = Path("prompts")
    configs_dir: Path = Path("configs")
    reports_dir: Path = Path("reports")

    max_query_rewrites: int = Field(default=2, ge=0)
    max_alias_expansions: int = Field(default=2, ge=0)
    max_retrieval_rounds: int = Field(default=3, ge=1)
    max_answer_repairs: int = Field(default=1, ge=0)

    # Legacy aliases kept during migration.
    parsed_dir: Path = Path("data/interim")
    processed_dir: Path = Path("data/knowledge")
    indices_dir: Path = Path("data/indexes")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    def ensure_runtime_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.raw_dir,
            self.interim_dir,
            self.knowledge_dir,
            self.indexes_dir,
            self.review_dir,
            self.manifests_dir,
            self.bm25_dir,
            self.lancedb_dir,
            self.reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()