"""Конфигурация приложения и настройка логирования."""

import logging
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    """Глобальные настройки приложения из переменных окружения (.env)."""

    api_key: str = 'secret-api-key'
    debug: bool = False

    use_mock_provider: bool = True
    poll_delay: float = 0.5
    inter_sensor_delay: float = 0.25

    serial_port: str = '/dev/ttyUSB0'
    serial_baudrate: int = 9600
    serial_bytesize: int = 8
    serial_parity: str = 'N'
    serial_stopbits: int = 1
    serial_timeout: float = 0.2

    model_config = SettingsConfigDict(
        env_file=(BASE_DIR.parent / '.env', BASE_DIR / '.env', '.env'),
        env_file_encoding='utf-8',
        extra='ignore',
    )

    @property
    def serial_settings(self) -> dict[str, Any]:
        """Сформировать словарь настроек COM-порта для pyserial."""
        return {
            'port': self.serial_port,
            'baudrate': self.serial_baudrate,
            'bytesize': self.serial_bytesize,
            'parity': self.serial_parity,
            'stopbits': self.serial_stopbits,
            'timeout': self.serial_timeout,
        }


config = Config()
logging_level = logging.DEBUG if config.debug else logging.INFO


def configure_logging(level=logging_level):
    """Настроить базовую конфигурацию логирования."""
    logging.basicConfig(
        level=level,
        datefmt='%Y-%m-%d %H:%M:%S',
        format='[%(asctime)s.%(msecs)03d] %(module)10s:%(lineno)-3d '
        '%(levelname)-7s - %(message)s',
    )
