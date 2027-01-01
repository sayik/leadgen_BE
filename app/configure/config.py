from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Leadgen API"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    secret_key: str = "unsafe-development-secret-change-me"
    access_token_expire_minutes: int = 30
    cors_origins: list[str] = ["http://localhost:3000"]
    default_timezone: str = "Asia/Kolkata"

    ORGANIZATION_ID: str = "default"
    LOCAL_DEMO_ADMIN: bool = False
    SEED_LOCAL_OVERVIEW: bool = False
    AWS_REGION: str = "ap-south-1"
    DYNAMODB_TABLE_CUSTOMER: str = "leadgen_customer"
    DYNAMODB_TABLE_EMPLOYEE: str = "leadgen-employee"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


settings = Settings()
