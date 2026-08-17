from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """
    Centralised configuration. Every value is read from the environment
    (via .env in development), never hardcoded - so the same codebase runs
    against SQLite locally and PostgreSQL in production without a code
    change, and secrets never live in source control.
    """

    database_url: str = "sqlite:///./inventory.db"
    secret_key: str = "dev-secret-key-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    webhook_secret: str = "dev-webhook-secret"

    class Config:
        env_file = ".env"


settings = Settings()
