"""Стартовая конфигурация опрашиваемых приборов."""

from typing import Any

from app.owen_drivers.modbus_mk110 import ModbusMK110
from app.owen_drivers.modbus_pvt110 import ModbusPVT110
from app.owen_drivers.owen_ci8 import OwenCI8
from app.owen_drivers.watchdog import FrozenValueWatchdog

# Стартовые настройки приборов на чтение (используются при первом запуске)
sensors_settings: list[dict[str, Any]] = [
    {
        # Пример настройки для прибора СИ8
        'name': 'dev1_ci8',
        'driver': OwenCI8,
        'addr': 2,
        'addr_len': 8,
        'parameter': OwenCI8.DCNT,
        'watchdog': None,
    },
    {
        # Пример настройки прибора для ПВТ-110
        'name': 'dev1_pvt',
        'driver': ModbusPVT110,
        'addr': 16,
        'watchdog': FrozenValueWatchdog(threshold=10),
    },
    {
        # Пример настройки прибора для МК-110
        "name": "dev1_mk",
        "driver": ModbusMK110,
        "addr": 16,
        "watchdog": None,
    }
]