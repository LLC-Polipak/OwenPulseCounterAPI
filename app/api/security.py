"""Модуль безопасности и проверки авторизации по API-ключу."""

import secrets
from typing import Annotated

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.api.config import config

api_key_header = APIKeyHeader(name='X-API-KEY', auto_error=False)


async def verify_api_key(
    api_key: Annotated[str | None, Security(api_key_header)] = None,
) -> str:
    """Проверить валидность переданного заголовка X-API-KEY."""
    if not api_key or not secrets.compare_digest(api_key, config.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Неверный или отсутствующий X-API-KEY',
        )
    return api_key
