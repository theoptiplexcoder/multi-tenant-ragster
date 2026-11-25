from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
   )
    # Legacy JWT settings are accepted for existing .env files but no longer used.
    jwt_secret: str | None = None
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30
    llm_api_key: str
    AZURE_OPENAI_API_KEY: str
    AZURE_OPENAI_ENDPOINT: str
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT: str = "text-embedding-3-small"
    AZURE_OPENAI_API_VERSION: str | None = None
    PINECONE_INDEX_HOST: str | None = None
    PINECONE_API_KEY: str
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str


settings = Settings()
