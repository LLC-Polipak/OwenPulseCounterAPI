"""Зависимости FastAPI для внедрения сервисов и проверки авторизации."""

import secrets
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.api.config import config

if TYPE_CHECKING:
    from app.owen_poller.device_registry import DeviceRegistry
    from app.owen_poller.poller import SensorsPoller

api_key_header = APIKeyHeader(name='X-API-KEY', auto_error=False)


async def verify_api_key(
    api_key: str | None = Security(api_key_header),
) -> str:
    """Проверить валидность переданного заголовка X-API-KEY."""
    if not api_key or not secrets.compare_digest(api_key, config.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Неверный или отсутствующий X-API-KEY',
        )
    return api_key


async def get_sensor_poller(request: Request) -> 'SensorsPoller':
    """Получить экземпляр поллера сенсоров из состояния приложения."""
    return request.app.state.sensor_poller


async def get_device_registry(request: Request) -> 'DeviceRegistry':
    """Получить экземпляр реестра устройств из состояния приложения."""
    return request.app.state.sensor_poller.registry
