from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# src/backend/app/config.py -> repo root is three parents up from this file's directory.
REPO_ROOT = Path(__file__).resolve().parents[3]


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
    gemini_model: str = "gemini-2.0-flash"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    knowledge_base_dir: str = "data/support_assistant_rag_knowledge_base"
    chroma_path: str = "data/chroma"
    # Retrieval: how many chunks to consider, and a noise floor for cosine similarity.
    # Calibrated on the pack's evaluation questions: the lowest correct match scored 0.263, and the
    # clearly off-topic question ("weather in Paris") scored 0.046. This is NOT an answerability
    # test: unanswerable but related questions score up to ~0.48, so the generator must enforce
    # citations before answering.
    rag_top_k: int = 4
    rag_min_score: float = 0.2
    # Hybrid = dense gate + BM25/dense rank fusion. False = dense ranking only.
    rag_hybrid_enabled: bool = True
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]


settings = Settings()
