from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # FastAPI
    APP_NAME: str = "Madar AI SQL Agent"
    APP_ENV: str = "development"
    APP_PORT: int = 8100
    DEBUG: bool = True

    # OpenAI
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "o4-mini"

    # Azure OpenAI (alternative) — set in .env, never commit keys
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_DEPLOYMENT: str = "o4-mini"
    AZURE_OPENAI_API_VERSION: str = "2025-01-01-preview"
    USE_AZURE: bool = True  # Changed to True

    # PostgreSQL (same as Madar)
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USERNAME: str = "postgres"
    DB_PASSWORD: str = ""  # Set in .env
    DB_NAME: str = "madar_dev_db"
    DB_SCHEMA: str = "madar_schema"

    # pgvector schema (separate schema for AI tables)
    AI_DB_SCHEMA: str = "ai_schema"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_AI_DB: int = 2  # Separate Redis DB for AI session memory

    # Inter-service auth — set in .env, must match Madar's SECRET_KEY_AUTH
    SERVICE_SECRET_KEY: str = ""
    MADAR_API_URL: str = "http://localhost:3000"

    # Embedding model (Hugging Face)
    EMBEDDING_MODEL: str = "BAAI/bge-large-en-v1.5"
    EMBEDDING_DIMENSION: int = 1024

    # Reranker model (Hugging Face cross-encoder)
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # RAG
    RAG_TOP_K: int = 5

    # Memory
    SHORT_TERM_MEMORY_SIZE: int = 10
    SHORT_TERM_MEMORY_TTL: int = 3600  # 1 hour

    # SQL Safety
    MAX_RESULT_ROWS: int = 500
    QUERY_TIMEOUT_SECONDS: int = 30

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
