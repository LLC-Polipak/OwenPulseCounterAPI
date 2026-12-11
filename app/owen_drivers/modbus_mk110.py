"""Драйвер для работы с модулем ввода/вывода ОВЕН МК110-224.8Д.4Р по Modbus RTU."""

import logging
import struct
import time
from typing import Any

from app.owen_drivers.base_driver import BaseDriver
from app.owen_drivers.exceptions import (
    CRCCheckError,
    ModbusProtocolError,
    PacketLenError,
)
from app.owen_poller.enums import SensorStatus
from app.owen_poller.formatters import DiscreteIOFormatter
from app.owen_poller.state import SensorRuntimeState
from app.providers.base_provider import BaseDataProvider

logger = logging.getLogger(__name__)


class ModbusMK110(BaseDriver):
    """Драйвер для работы с модулем ОВЕН МК110-224.8Д.4Р по протоколу Modbus RTU.

    Осуществляет чтение битовых масок дискретных входов (8 шт.) и релейных
    выходов (4 шт.), а также управление релейными выходами.
    """

    formatter_class = DiscreteIOFormatter
    poll_priority = 2
    poll_interval = 0.5

    min_success_rate: float = 0.5

    __FAILED_ATTEMPTS: int = 3

    # Количество каналов в МК110-224.8Д.4Р
    __INPUTS_COUNT: int = 8
    __OUTPUTS_COUNT: int = 4
    __MAX_OUTPUTS_MASK: int = 0x0F  # 15 (4 бита: 0..3)

    # Адреса регистров Modbus (согласно РЭ МК110-8Д.4Р)
    __REG_OUTPUTS: int = 50  # 0x0032 - битовая маска выходов (ВЭ 1..4)
    __REG_INPUTS: int = 51   # 0x0033 - битовая маска входов (DI 1..8)

    # Коды функций Modbus
    __FUNC_READ_HOLDING_REGISTERS: int = 3
    __FUNC_WRITE_MULTIPLE_REGISTERS: int = 16  # 0x10 (поддерживается всеми версиями HW)

    __REGS_UINT16_COUNT: int = 1
    __WRITE_BYTE_COUNT: int = 2

    __READ_RESPONSE_EXPECTED_LEN: int = 7
    __WRITE_RESPONSE_EXPECTED_LEN: int = 8

    __MODBUS_ERROR_OFFSET: int = 0x80

    MODBUS_ERRORS: dict[int, str] = {
        1: 'Illegal Function',
        2: 'Illegal Data Address',
        3: 'Illegal Data Value',
        4: 'Slave Device Failure',
    }

    # Константы для расчета CRC16
    __CRC_INIT: int = 0xFFFF
    __CRC_POLYNOMIAL: int = 0xA001

    # Форматы упаковки/распаковки
    __FORMAT_READ_REQUEST: str = '>BBHH'
    __FORMAT_WRITE_REQUEST: str = '>BBHHBH'
    __FORMAT_CRC: str = '<H'
    __FORMAT_UINT16: str = '>H'

    # Срезы для парсинга байтовых ответов
    __PAYLOAD_UINT16_SLICE: slice = slice(3, 5)
    __CRC_RECEIVED_SLICE: slice = slice(-2, None)
    __CRC_CALC_DATA_SLICE: slice = slice(0, -2)

    __READ_DELAY: float = 0

    # Ключи результирующего словаря
    __KEY_INPUTS_MASK: str = 'inputs_mask'
    __KEY_OUTPUTS_MASK: str = 'outputs_mask'
    __KEY_INPUTS: str = 'inputs'
    __KEY_OUTPUTS: str = 'outputs'
    __KEY_HW_CODE: str = 'hardware_code'
    __KEY_HW_IS_OK: str = 'is_ok'
    __KEY_HW_DESC: str = 'description'

    def __init__(self, addr: int, **kwargs):
        super().__init__(addr, **kwargs)

    def _calculate_crc(self, data: bytes) -> int:
        """Рассчитать контрольную сумму CRC16 для протокола Modbus RTU.

        Args:
            data: Пакет байтов для расчета.

        Returns:
            Вычисленное значение CRC.
        """
        crc = self.__CRC_INIT
        for pos in data:
            crc ^= pos
            for _ in range(8):
                if (crc & 1) != 0:
                    crc >>= 1
                    crc ^= self.__CRC_POLYNOMIAL
                else:
                    crc >>= 1
        return crc

    def _execute_modbus_pdu(
        self,
        provider: BaseDataProvider,
        func_code: int,
        request_pdu: bytes,
        expected_len: int,
    ) -> bytes:
        """Подписать пакет CRC16, отправить в порт и провалидировать ответ.

        Args:
            provider: Провайдер связи (COM-порт или Mock).
            func_code: Код функции Modbus (0x03, 0x10 и т.д.).
            request_pdu: Сформированный заголовок и тело запроса без CRC.
            expected_len: Ожидаемая длина ответа в байтах (0 = не ждать ответа).

        Returns:
            Валидный массив байт ответа.
        """
        crc = self._calculate_crc(request_pdu)
        request = request_pdu + struct.pack(self.__FORMAT_CRC, crc)

        provider.clear_buffers()
        provider.write(request)
        time.sleep(self.__READ_DELAY)

        response = provider.read(expected_len)

        if expected_len == 0:
            return b''

        if len(response) == 0:
            raise TimeoutError(f'МК110 (адрес {self.addr}) не ответил.')

        if len(response) > 1 and response[1] == (
            func_code + self.__MODBUS_ERROR_OFFSET
        ):
            error_code = response[2] if len(response) > 2 else -1
            error_msg = self.MODBUS_ERRORS.get(error_code, 'Неизвестная ошибка')
            raise ModbusProtocolError(f'Код {error_code} - {error_msg}')

        if len(response) < expected_len:
            raise PacketLenError(response)

        received_crc = struct.unpack(
            self.__FORMAT_CRC, response[self.__CRC_RECEIVED_SLICE]
        )[0]
        if received_crc != self._calculate_crc(response[self.__CRC_CALC_DATA_SLICE]):
            raise CRCCheckError(response)

        return response

    def _read_register(self, provider: BaseDataProvider, register_addr: int) -> int:
        """Считать один 16-битный регистр (Uint16) функцией 0x03.

        Args:
            provider: Поставщик данных.
            register_addr: Адрес регистра Modbus.

        Returns:
            Целочисленное значение регистра (0..65535).
        """
        request_pdu = struct.pack(
            self.__FORMAT_READ_REQUEST,
            self.addr,
            self.__FUNC_READ_HOLDING_REGISTERS,
            register_addr,
            self.__REGS_UINT16_COUNT,
        )
        response = self._execute_modbus_pdu(
            provider=provider,
            func_code=self.__FUNC_READ_HOLDING_REGISTERS,
            request_pdu=request_pdu,
            expected_len=self.__READ_RESPONSE_EXPECTED_LEN,
        )
        return struct.unpack(
            self.__FORMAT_UINT16, response[self.__PAYLOAD_UINT16_SLICE]
        )[0]

    def _write_register(
        self, provider: BaseDataProvider, register_addr: int, value: int
    ) -> None:
        """Записать один 16-битный регистр функцией 0x10 (Write Multiple Registers).

        Args:
            provider: Поставщик данных.
            register_addr: Адрес регистра Modbus.
            value: Записываемое значение (Uint16).
        """
        request_pdu = struct.pack(
            self.__FORMAT_WRITE_REQUEST,
            self.addr,
            self.__FUNC_WRITE_MULTIPLE_REGISTERS,
            register_addr,
            self.__REGS_UINT16_COUNT,
            self.__WRITE_BYTE_COUNT,
            value,
        )
        self._execute_modbus_pdu(
            provider=provider,
            func_code=self.__FUNC_WRITE_MULTIPLE_REGISTERS,
            request_pdu=request_pdu,
            expected_len=self.__WRITE_RESPONSE_EXPECTED_LEN,
        )

    @classmethod
    def _unpack_bits(cls, mask: int, count: int) -> dict[str, bool]:
        """Преобразовать битовую маску в словарь состояний по номерам каналов.

        Args:
            mask: Целочисленная битовая маска.
            count: Количество каналов (8 для входов, 4 для выходов).

        Returns:
            Словарь вида {'1': True, '2': False, ...}.
        """
        return {str(i): bool(mask & (1 << (i - 1))) for i in range(1, count + 1)}

    def read_parameter(
        self, provider: BaseDataProvider, **kwargs
    ) -> dict[str, Any] | None:
        """Считать состояние всех дискретных входов и релейных выходов прибора.

        Args:
            provider: Поставщик данных.
            **kwargs: Не используется в данном драйвере.

        Returns:
            Словарь с битовыми масками и расшифровкой по каналам, либо None при сбое.
        """
        try:
            inputs_raw = self._read_register(provider, self.__REG_INPUTS) & 0xFF
            time.sleep(self.__READ_DELAY)
            outputs_raw = (
                self._read_register(provider, self.__REG_OUTPUTS)
                & self.__MAX_OUTPUTS_MASK
            )

            return {
                self.__KEY_INPUTS_MASK: inputs_raw,
                self.__KEY_OUTPUTS_MASK: outputs_raw,
                self.__KEY_INPUTS: self._unpack_bits(inputs_raw, self.__INPUTS_COUNT),
                self.__KEY_OUTPUTS: self._unpack_bits(
                    outputs_raw, self.__OUTPUTS_COUNT
                ),
            }
        except TimeoutError:
            raise
        except Exception as e:
            logger.error(f'Modbus MK110 Error (addr={self.addr}): {e}')
            return None

    def write_outputs_mask(self, provider: BaseDataProvider, mask: int) -> bool:
        """Установить битовую маску всех 4 релейных выходов (0..15).

        Args:
            provider: Провайдер связи.
            mask: Битовая маска выходов (от 0 до 15).

        Returns:
            True, если запись прошла успешно.
        """
        if not 0 <= mask <= self.__MAX_OUTPUTS_MASK:
            raise ValueError(
                f'Маска выходов должна быть в диапазоне 0..{self.__MAX_OUTPUTS_MASK}'
            )
        try:
            self._write_register(provider, self.__REG_OUTPUTS, mask)
            return True
        except Exception as e:
            logger.error(f'Ошибка записи маски выходов МК110 (addr={self.addr}): {e}')
            return False

    def set_relay(
        self, provider: BaseDataProvider, relay_num: int, enable: bool
    ) -> bool:
        """Включить или выключить один конкретный релейный выход (1..4).

        Считывает текущую маску выходов, изменяет целевой бит и записывает обратно.

        Args:
            provider: Провайдер связи.
            relay_num: Номер реле (от 1 до 4).
            enable: True — замкнуть реле, False — разомкнуть.

        Returns:
            True, если команда успешно выполнена прибором.
        """
        if not 1 <= relay_num <= self.__OUTPUTS_COUNT:
            raise ValueError(
                f'Номер реле должен быть от 1 до {self.__OUTPUTS_COUNT}'
            )
        try:
            current_mask = (
                self._read_register(provider, self.__REG_OUTPUTS)
                & self.__MAX_OUTPUTS_MASK
            )
            bit = 1 << (relay_num - 1)
            if enable:
                new_mask = current_mask | bit
            else:
                new_mask = current_mask & ~bit

            self._write_register(provider, self.__REG_OUTPUTS, new_mask)
            return True
        except Exception as e:
            logger.error(
                f'Ошибка переключения реле №{relay_num} на МК110 (addr={self.addr}): {e}'
            )
            return False

    def calculate_minute_metric(
        self, start_val: dict | None, end_val: dict | None
    ) -> dict | None:
        """Вернуть последнее зафиксированное состояние входов и выходов за минуту."""
        return end_val

    def calculate_instant_metric(
        self, curr_val: dict, prev_val: dict, duration_sec: float
    ) -> dict:
        """Вернуть текущее состояние входов и выходов."""
        return curr_val

    def get_status(
        self, metric: dict | None, state: SensorRuntimeState
    ) -> SensorStatus:
        """Определить статус связи с модулем МК110."""
        if state.consecutive_fails >= self.__FAILED_ATTEMPTS:
            return SensorStatus.OFFLINE

        rate = self.calculate_success_rate(state.attempt_count, state.success_count)
        if state.attempt_count > 0 and rate < self.min_success_rate:
            return SensorStatus.UNKNOWN

        if metric is None:
            return SensorStatus.UNKNOWN

        return SensorStatus.OK

    def reboot(self, provider: BaseDataProvider) -> bool:
        """Вернуть False (МК110 не поддерживает программную перезагрузку по Modbus)."""
        return False

    def read_device_status(self, provider: BaseDataProvider) -> dict[str, Any] | None:
        """Проверить доступность прибора чтением регистров входов и выходов."""
        data = self.read_parameter(provider)
        if data is None:
            return None

        return {
            self.__KEY_HW_CODE: 0,
            self.__KEY_HW_IS_OK: True,
            self.__KEY_HW_DESC: 'Норма',
            self.__KEY_INPUTS_MASK: data[self.__KEY_INPUTS_MASK],
            self.__KEY_OUTPUTS_MASK: data[self.__KEY_OUTPUTS_MASK],
        }
