"""Central config for Task 3, same pattern as Task 1's config.py: one typed
Settings object, importable everywhere, env-overridable."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Task 1's API -- Feasibility Agent calls this to check whether a client
    # ask is already solved by an existing product setting before assuming
    # it needs custom code.
    knowledge_brain_url: str = "http://localhost:8000"
    knowledge_brain_timeout_seconds: float = 8.0
    knowledge_brain_max_retries: int = 2

    # Claude models. Fast for cheap structured extraction/classification
    # steps, strong for the reasoning-heavy scope/estimate/proposal steps --
    # same routing-across-models pattern as Tasks 1 and 2, justified with
    # real numbers in EVALS.md.
    model_fast: str = "claude-haiku-4-5-20251001"
    model_strong: str = "claude-opus-4-5-20251101"

    data_dir: Path = Path(__file__).parent / "data"
    output_dir: Path = Path(__file__).parent / "data" / "output"
    approvals_path: Path = Path(__file__).parent / "data" / "approvals.jsonl"
    baselines_dir: Path = Path(__file__).parent / "data" / "baselines"

    # Long-transcript handling: above this character count, the transcript
    # loader map-reduce-summarizes in chunks before the Transcript Analyst
    # sees the whole thing, instead of handing one giant blob to one call.
    transcript_chunk_chars: int = 6000
    transcript_chunk_overlap_chars: int = 300


settings = Settings()


def ensure_dirs() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.baselines_dir.mkdir(parents=True, exist_ok=True)


ensure_dirs()
