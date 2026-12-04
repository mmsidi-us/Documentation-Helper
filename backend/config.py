from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    secret_key: str = "dev-secret-key-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 120

    database_url: str = "sqlite:///./doc_helper.db"
    chroma_path: str = "./rag_db"
    collection_name: str = "company_docs"

    ollama_url: str = "http://localhost:11434"
    model_name: str = "llama3.2:1b"
    ollama_timeout_seconds: int = 120

    chunk_size: int = 450
    chunk_overlap: int = 75
    top_k: int = 3
    max_distance_threshold: float = 1.35

    allowed_departments: tuple[str, ...] = ("Engineering", "HR", "Finance", "Operations")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()