"""
RESERVA Application Configuration
Loads environment variables using Pydantic v2 Settings.
"""
import os
from typing import List
from dotenv import load_dotenv

# Preload .env if available
load_dotenv()

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    
    class Settings(BaseSettings):
        model_config = SettingsConfigDict(
            env_file=".env",
            env_file_encoding="utf-8",
            extra="ignore"
        )
        
        # Project & Environment
        PROJECT_NAME: str = "RESERVA"
        VERSION: str = "2.11.0"
        ENVIRONMENT: str = "development"
        DEBUG: bool = True
        LOG_LEVEL: str = "INFO"
        
        # Database
        DATABASE_URL: str = os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://reserva_user:reserva_password@localhost:5432/reserva_db"
        )
        DB_POOL_SIZE: int = 10
        DB_MAX_OVERFLOW: int = 20
        DB_POOL_PRE_PING: bool = True
        
        # Security & Secrets
        JWT_SECRET: str = os.getenv(
            "JWT_SECRET",
            "dev_jwt_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        JWT_ALGORITHM: str = "HS256"
        ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
        
        REFRESH_TOKEN_SECRET: str = os.getenv(
            "REFRESH_TOKEN_SECRET",
            "dev_refresh_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        REFRESH_TOKEN_EXPIRE_DAYS: int = 7
        REFRESH_TOKEN_GRACE_WINDOW_SECONDS: int = 30
        
        CSRF_SECRET: str = os.getenv(
            "CSRF_SECRET",
            "dev_csrf_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        PAYMENT_WEBHOOK_SECRET: str = os.getenv(
            "PAYMENT_WEBHOOK_SECRET",
            "dev_webhook_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        
        # Service URLs & CORS
        FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")
        ALLOWED_ORIGINS: List[str] = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]

except ImportError:
    from pydantic import BaseModel
    
    class Settings(BaseModel):
        PROJECT_NAME: str = "RESERVA"
        VERSION: str = "2.11.0"
        ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
        DEBUG: bool = os.getenv("DEBUG", "true").lower() == "true"
        LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
        
        DATABASE_URL: str = os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://reserva_user:reserva_password@localhost:5432/reserva_db"
        )
        DB_POOL_SIZE: int = 10
        DB_MAX_OVERFLOW: int = 20
        DB_POOL_PRE_PING: bool = True
        
        JWT_SECRET: str = os.getenv(
            "JWT_SECRET",
            "dev_jwt_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        JWT_ALGORITHM: str = "HS256"
        ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
        
        REFRESH_TOKEN_SECRET: str = os.getenv(
            "REFRESH_TOKEN_SECRET",
            "dev_refresh_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        REFRESH_TOKEN_EXPIRE_DAYS: int = 7
        REFRESH_TOKEN_GRACE_WINDOW_SECONDS: int = 30
        
        CSRF_SECRET: str = os.getenv(
            "CSRF_SECRET",
            "dev_csrf_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        PAYMENT_WEBHOOK_SECRET: str = os.getenv(
            "PAYMENT_WEBHOOK_SECRET",
            "dev_webhook_secret_key_change_in_prod_min_32_characters_long_12345"
        )
        
        FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")
        ALLOWED_ORIGINS: List[str] = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]

settings = Settings()

