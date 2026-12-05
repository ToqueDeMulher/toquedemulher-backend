from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.database_url import (
    DEFAULT_SUPABASE_PROJECT_REF,
    database_engine_options,
    resolve_database_url,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE_PATH = ROOT_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = ""
    SQL_ECHO: bool = False
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_MODE: str = "auto"
    DB_CONNECT_TIMEOUT: int = Field(default=10, ge=1)
    DB_POOL_TIMEOUT: int = Field(default=10, ge=1)
    VERCEL: bool = False

    CORS_ORIGINS: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:3001,"
        "http://127.0.0.1:3001,"
        "http://localhost:5173,"
        "http://127.0.0.1:5173"
    )
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    FRONTEND_SUCCESS_URL: str = "http://localhost:5173/checkout/success"
    FRONTEND_PENDING_URL: str = "http://localhost:5173/checkout/pending"
    FRONTEND_FAILURE_URL: str = "http://localhost:5173/checkout/failure"
    FRONTEND_URL: str = "http://localhost:5173"
    GOOGLE_CLIENT_ID: str = ""
    VITE_GOOGLE_CLIENT_ID: str = ""

    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    EMAIL_FROM: str = "noreply@toquedemulher.com.br"
    EMAIL_FROM_NAME: str = "Toque de Mulher"
    CONTACT_RECIPIENT_EMAIL: str = ""
    STORE_CONTACT_EMAIL: str = ""
    EMAIL_CONFIRMATION_REQUIRED: bool = False
    EMAIL_CONFIRMATION_EXPIRE_MINUTES: int = 1440
    EMAIL_CONFIRMATION_TEMPLATE_PATH: str = "supabase/templates/confirmation.html"

    SUPABASE_PROJECT_REF: str = DEFAULT_SUPABASE_PROJECT_REF
    SUPABASE_DB_PASSWORD: str = ""
    SUPABASE_DB_USER: str = "postgres"
    SUPABASE_DB_NAME: str = "postgres"
    SUPABASE_DB_HOST: str = ""
    SUPABASE_DB_PORT: int = 5432
    SUPABASE_DB_SSLMODE: str = "require"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_BUCKET: str = "product-images"
    SUPABASE_FOLDER: str = "products"
    SUPABASE_TIMEOUT: float = 20.0
    PRODUCT_IMAGE_MAX_BYTES: int = 5 * 1024 * 1024
    # Homepage banners live in the same public bucket, under their own folder.
    SUPABASE_BANNER_FOLDER: str = "banners"
    BANNER_IMAGE_MAX_BYTES: int = 5 * 1024 * 1024
    CREATE_TABLES_ON_STARTUP: bool = False

    PAYMENT_PROVIDER: Literal["abacatepay", "stripe"] = "abacatepay"
    ABACATEPAY_API_KEY: str = ""
    ABACATEPAY_WEBHOOK_SECRET: str = ""
    ABACATEPAY_DEV_MODE: bool = True
    ABACATEPAY_CARD_ENABLED: bool = False

    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""

    # Mercado Pago (usado por payment_service.py)
    MERCADOPAGO_ACCESS_TOKEN: str = ""

    # Melhor Envio: secrets remain exclusively on the backend.
    MELHOR_ENVIO_ENVIRONMENT: str = "sandbox"
    MELHOR_ENVIO_CLIENT_ID: str = ""
    MELHOR_ENVIO_CLIENT_SECRET: str = ""
    MELHOR_ENVIO_REDIRECT_URI: str = "http://localhost:8000/api/v1/shipping/oauth/callback"
    MELHOR_ENVIO_USER_AGENT: str = ""
    MELHOR_ENVIO_SENDER: str = "{}"
    MELHOR_ENVIO_SERVICES: str = "1,2,3,4"
    MELHOR_ENVIO_TIMEOUT: float = 10.0
    MELHOR_ENVIO_QUOTE_TTL_MINUTES: int = 15
    MELHOR_ENVIO_FREE_SHIPPING_THRESHOLD: float = 0.0

    # Upload
    UPLOAD_DIR: str = "uploads"

    @property
    def google_client_id(self) -> str:
        return self.GOOGLE_CLIENT_ID.strip() or self.VITE_GOOGLE_CLIENT_ID.strip()

    @property
    def database_url(self) -> str:
        return resolve_database_url(self)

    @property
    def db_engine_options(self) -> dict[str, object]:
        return database_engine_options(
            self.database_url,
            echo=self.SQL_ECHO,
            pool_size=self.DB_POOL_SIZE,
            max_overflow=self.DB_MAX_OVERFLOW,
            pool_recycle=self.DB_POOL_RECYCLE,
            pool_mode=self.DB_POOL_MODE,
            connect_timeout=self.DB_CONNECT_TIMEOUT,
            pool_timeout=self.DB_POOL_TIMEOUT,
            serverless=self.VERCEL,
        )


settings = Settings()
