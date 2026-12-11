"""Pydantic-схемы запросов и ответов для обработчиков API."""

from typing import Literal

from pydantic import BaseModel, Field


class SensorCreateRequest(BaseModel):
    """Схема запроса на добавление или обновление сенсора в списке опроса."""

    name: str = Field(..., min_length=1, description='Уникальное имя сенсора (РЦ)')
    driver: Literal['ci8', 'pvt110'] = Field(
        'ci8', description='Тип драйвера устройства (ci8 или pvt110)'
    )
    addr: int = Field(..., ge=0, description='Сетевой адрес устройства')
    addr_len: int = Field(8, description='Длина адреса для протокола ОВЕН (8 или 11)')
    parameter: Literal['DCNT', 'DSPD', 'DTMR'] | None = Field(
        'DCNT', description='Запрашиваемый параметр для счетчика СИ8'
    )
    watchdog_threshold: int | None = Field(
        None, ge=2, description='Порог срабатывания сторожевого таймера заморозки'
    )


class RelayStateRequest(BaseModel):
    """Схема запроса на переключение одного релейного выхода."""

    enable: bool = Field(
        ..., description='True — включить (замкнуть), False — выключить'
    )


class RelayMaskRequest(BaseModel):
    """Схема запроса на установку битовой маски всех релейных выходов."""

    mask: int = Field(
        ..., ge=0, le=15, description='Битовая маска выходов 1..4 (от 0 до 15)'
    )


class MockInputsRequest(BaseModel):
    """Схема для имитации состояния дискретных входов МК110 на Mock-провайдере."""

    mask: int = Field(
        ...,
        ge=0,
        le=255,
        description='Битовая маска входов 1..8 (0 — все разомкнуты, 1 — замкнут вход №1)',
    )
