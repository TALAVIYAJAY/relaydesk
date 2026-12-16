from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    instance_id: str = "backend-1"
    database_url: str = "postgresql+asyncpg://relaydesk:relaydesk_dev_pass@postgres:5432/relaydesk"
    redis_url: str = "redis://redis:6379/0"

    jwt_secret: str = "change-me-to-a-long-random-secret-in-production"
    visitor_token_secret: str = "change-me-to-another-long-random-secret"
    jwt_expire_minutes: int = 720

    admin_email: str = "admin@relaydesk.com"
    admin_password: str = "Admin@12345"
    admin_name: str = "Admin User"

    widget_host: str = "http://localhost"
    api_host: str = "http://localhost"
    cors_origins: str = "http://localhost,http://localhost:3000,http://localhost:8080"

    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_from: str = "noreply@relaydesk.com"

    default_max_open_chats: int = 5
    max_message_length: int = 2000
    widget_session_rate_limit: int = 2000
    login_max_attempts: int = 5
    login_lockout_seconds: int = 300

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
