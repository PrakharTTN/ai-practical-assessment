from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

def _repo_root(config_file: Path) -> Path:
    """Repo root for a checkout (src/backend/app/config.py -> three levels above ``app/``).

    In Docker the backend is mounted at /app, so the path is only /app/app/config.py and has no
    such ancestor. Fall back to the topmost directory there; the container uses absolute paths
    from the environment, so the fallback is never used to locate data.
    """
    parents = config_file.resolve().parents
    return parents[3] if len(parents) > 3 else parents[-1]


REPO_ROOT = _repo_root(Path(__file__))


def resolve_repo_path(value: str) -> Path:
    """Relative paths are resolved against the repo root, not the process working directory."""
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql://ticket_user:changeme@localhost:5432/tickets_db"
    jwt_secret: str = "change-me-to-a-long-random-string"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    # AI assistant — empty key means the assistant reports "LLM unavailable" instead of crashing.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_ms: int = 20000
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    knowledge_base_dir: str = "data/support_assistant_rag_knowledge_base"
    chroma_path: str = "data/chroma"
    # Retrieval: how many chunks to return, and a noise floor for cosine similarity.
    # top_k = 6 (was 4): with list-aware chunking, small FAQ entries can crowd a relevant long chunk
    # out of the top 4 (eval a03). 6 recovers it in dense mode; see test-results.md Phase 2e.
    # Calibrated on the pack's evaluation questions: the lowest correct match scored 0.263, and the
    # clearly off-topic question ("weather in Paris") scored 0.046. This is NOT an answerability
    # test: unanswerable but related questions score up to ~0.48, so the generator must enforce
    # citations before answering.
    rag_top_k: int = 6
    rag_min_score: float = 0.2
    # Hybrid = dense gate + BM25/dense rank fusion. False = dense ranking only.
    rag_hybrid_enabled: bool = True
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]


settings = Settings()
