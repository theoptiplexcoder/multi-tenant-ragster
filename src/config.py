from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
    # Legacy JWT settings are accepted for existing .env files but no longer used.
    jwt_secret: str | None = None
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30
    # Optional credentials stay tied to their specific provider. Azure
    # Document Intelligence keys are not Azure OpenAI credentials.
    llm_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_API_KEY", "GROQ_API_KEY"),
    )
    AZURE_OPENAI_API_KEY: str | None = None
    AZURE_OPENAI_ENDPOINT: str | None = None
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT: str = "text-embedding-3-small"
    AZURE_OPENAI_API_VERSION: str | None = None
    PINECONE_INDEX_HOST: str | None = None
    PINECONE_API_KEY: str
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    # Server-only key used for enterprise membership administration. Never expose it to clients.
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    frontend_url: str = "http://localhost:5173"
    sarvam_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("SARVAM_API_KEY", "RAG_SARVAM_API_KEY"),
    )
    rag_summary_api_key: str | None = None
    rag_summary_base_url: str | None = None
    rag_summary_model: str | None = None
    rag_unstructured_hires_enabled: bool = False


settings = Settings()
