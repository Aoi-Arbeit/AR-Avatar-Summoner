from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    SECRET_KEY: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    CORS_ORIGINS: str = 'http://localhost:5173,http://127.0.0.1:5173'
    RATE_LIMIT_MAX_ATTEMPTS: int = 5
    RATE_LIMIT_WINDOW_MINUTES: int = 1
    RATE_LIMIT_BLOCK_MINUTES: int = 15
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')

    @field_validator('SECRET_KEY')
    @classmethod
    def secret_is_configured(cls, value: str) -> str:
        if len(value.strip()) < 32 or value.lower() in {'change-me-in-production', 'changeme', 'secret'}:
            raise ValueError('SECRET_KEY must be a random secret of at least 32 characters')
        return value

    @field_validator('ACCESS_TOKEN_EXPIRE_MINUTES', 'RATE_LIMIT_MAX_ATTEMPTS', 'RATE_LIMIT_WINDOW_MINUTES', 'RATE_LIMIT_BLOCK_MINUTES')
    @classmethod
    def positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError('must be positive')
        return value

    @field_validator('CORS_ORIGINS')
    @classmethod
    def explicit_origins(cls, value: str) -> str:
        origins = [x.strip() for x in value.split(',') if x.strip()]
        for origin in origins:
            try:
                url = urlsplit(origin)
                if (url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password
                        or url.path or url.query or url.fragment or '*' in origin or url.port == 0):
                    raise ValueError('invalid origin')
            except ValueError:
                raise ValueError('CORS_ORIGINS must contain explicit HTTP(S) origins') from None
        if not origins:
            raise ValueError('CORS_ORIGINS cannot be empty')
        return ','.join(origins)


settings = Settings()
