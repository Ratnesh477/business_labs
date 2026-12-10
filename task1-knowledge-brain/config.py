"""
Central configuration for the Knowledge Brain.

Everything here can be overridden with environment variables (see .env.example).
Keeping it in one typed object means every module imports `settings` instead of
reading os.environ in five different places -- one source of truth, easy to
explain in a live review.
"""
from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Source help center -------------------------------------------------
    sitemap_url: str = "https://support.brilliantdirectories.com/support/sitemap.xml"
    user_agent: str = "AITechConsultant-KnowledgeBrain/1.0 (+capstone; polite-crawler; contact: student)"

    # --- Crawl politeness ----------------------------------------------------
    crawl_concurrency: int = 4          # max simultaneous requests
    crawl_delay_seconds: float = 0.75   # delay between requests per worker
    crawl_max_retries: int = 3
    crawl_backoff_base_seconds: float = 1.5
    crawl_timeout_seconds: float = 20.0

    # --- Storage ---------------------------------------------------------
    data_dir: Path = Path(__file__).parent / "data"
    db_path: Path = Path(__file__).parent / "data" / "knowledge_brain.db"
    manifest_path: Path = Path(__file__).parent / "data" / "manifest" / "ingestion_manifest.json"
    embedder_path: Path = Path(__file__).parent / "data" / "manifest" / "embedder.pkl"
    images_dir: Path = Path(__file__).parent / "data" / "images"

    # --- Chunking --------------------------------------------------------
    chunk_max_chars: int = 1200
    chunk_overlap_chars: int = 150

    # --- Retrieval ---------------------------------------------------------
    embedding_backend: str = "tfidf"   # "tfidf" | "sentence-transformers"
    retrieval_top_k: int = 5
    retrieval_min_score: float = 0.12   # below this, treat as "no good evidence"
    hybrid_semantic_weight: float = 0.65
    hybrid_keyword_weight: float = 0.35

    # --- Claude ------------------------------------------------------------
    anthropic_api_key: str | None = None
    # Routing: a cheap/fast model for classification-style work, a stronger one
    # for answer synthesis. Both are overridable so EVALS.md numbers can be
    # reproduced against whatever models are current when you run this.
    model_fast: str = "claude-haiku-4-5"
    model_strong: str = "claude-sonnet-4-5"
    vision_model: str = "claude-sonnet-4-5"

    # --- Escalation ----------------------------------------------------------
    escalation_confidence_threshold: float = 0.35

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
