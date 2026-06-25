"""Application settings loaded from environment variables."""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
from typing import List


ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    """Runtime configuration shared by API routes and services."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding='utf-8', extra='ignore')
    APP_NAME: str = 'Campus Agent API'
    DEBUG: bool = True
    DEMO_MODE: bool = True
    DATABASE_URL: str
    QDRANT_URL: str = 'http://localhost:6333'
    QDRANT_COLLECTION: str = 'campus_knowledge'
    OPENAI_BASE_URL: str = ''
    OPENAI_API_KEY: str = ''
    LLM_MODEL: str = 'deepseek-chat'
    EMBEDDING_MODEL: str = 'text-embedding-3-small'
    MODEL_PROVIDER: str = 'custom'
    EMBEDDING_PROVIDER: str = ''
    EMBEDDING_BASE_URL: str = ''
    EMBEDDING_API_KEY: str = ''
    DEEPSEEK_BASE_URL: str = 'https://api.deepseek.com/v1'
    DEEPSEEK_API_KEY: str = ''
    DEEPSEEK_LLM_MODEL: str = 'deepseek-chat'
    DEEPSEEK_EMBEDDING_MODEL: str = ''
    QWEN_BASE_URL: str = 'http://127.0.0.1:8001/v1'
    QWEN_API_KEY: str = ''
    QWEN_LLM_MODEL: str = 'qwen2.5-7b-instruct'
    QWEN_EMBEDDING_MODEL: str = ''
    TOP_K: int = 5
    CHUNK_SIZE: int = 700
    CHUNK_OVERLAP: int = 120
    CORS_ORIGINS: str = 'http://localhost:5173,http://127.0.0.1:5173'
    AUTH_TOKEN_SECRET: str = ''

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, value):
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value

    @property
    def cors_origins_list(self) -> List[str]:
        return [x.strip() for x in self.CORS_ORIGINS.split(',') if x.strip()]


settings = Settings()
