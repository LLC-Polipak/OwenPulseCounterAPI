"""Виртуальный поставщик данных для тестирования без физического оборудования."""

import logging
import random
import struct

from serial import SerialException

from app.providers.base_provider import BaseDataProvider

logger = logging.getLogger(__name__)


class MockDataProvider(BaseDataProvider):
    """«Умная» заглушка для тестирования без физического оборудования.

    Автоматически распознает запросы Modbus RTU и ОВЕН, генерирует реалистичные
    ответы и имитирует флуктуации физических величин.
    """

    def __init__(self, fail_rate: float = 0.05):
        self._is_open = False
        self.fail_rate = fail_rate
        self._response_buffer = b''

        self._ci8_counter = 100500  # Имитация наработанных импульсов
        self._pvt_temp = 24.0  # Базовая температура
        self._pvt_hum = 45.0  # Базовая влажность

        # Состояния виртуальных модулей МК110 (ключ — сетевой адрес прибора)
        # По умолчанию для любого адреса маска входов = 1
        self._mk110_inputs: dict[int, int] = {}
        self._mk110_outputs: dict[int, int] = {}

    @property
    def name(self) -> str:
        """Вернуть виртуальное имя порта."""
        return 'Smart-Mock-485'

    def connect(self) -> bool:
        """Имитировать успешное открытие системного порта."""
        self._is_open = True
        return True

    def disconnect(self) -> None:
        """Имитировать закрытие системного порта."""
        self._is_open = False

    @property
    def is_connected(self) -> bool:
        """Вернуть текущее состояние виртуального подключения."""
        return self._is_open

    def clear_buffers(self) -> None:
        """Очистить внутренний буфер ответа, имитируя сброс буферов ОС."""
        self._response_buffer = b''

    def set_mk110_inputs(self, addr: int, mask: int) -> None:
        """Установить виртуальную битовую маску входов МК110 (для тестирования).

        Args:
            addr: Сетевой адрес виртуального МК110.
            mask: Битовая маска входов 1..8 (0..255).
        """
        self._mk110_inputs[addr] = mask & 0xFF
        logger.info(
            f'[MOCK] МК110 (адрес {addr}): имитация дискретных входов '
            f'{self._mk110_inputs[addr]:08b} (маска={self._mk110_inputs[addr]})'
        )

    def write(self, data: bytes) -> None:
        """Перехватить запись в порт.

        Анализирует паттерн байтов, определяет протокол (Modbus или ОВЕН)
        и формирует соответствующий ответ во внутренний буфер.

        Args:
            data: Пакет байтов (запрос от драйвера).
        """
        if not self._is_open:
            raise SerialException('Попытка записи в закрытый Mock-порт')

        if random.random() < self.fail_rate:  # noqa: S311
            logger.debug(f'[MOCK {self.name}] Генерирую случайный сбой (обрыв ответа).')
            self._response_buffer = b''
            return

        if data.startswith(b'#') and data.endswith(b'\r'):
            self._response_buffer = self._handle_owen_protocol(data)

        elif (len(data) == 8 and data[1] in (0x03, 0x06)) or (
            len(data) == 11 and data[1] == 0x10
        ):
            self._response_buffer = self._handle_modbus_protocol(data)

        else:
            self._response_buffer = b''

    def read(self, size: int) -> bytes:
        """Имитировать побайтовое чтение из порта ОС.

        Отдает запрошенное количество байт из сформированного ранее буфера ответа.

        Args:
            size: Ожидаемое количество байт для чтения.

        Returns:
            Байты ответа или пустой `bytes`, если буфер пуст.
        """
        if not self._is_open:
            raise SerialException('Попытка чтения из закрытого Mock-порта')

        chunk = self._response_buffer[:size]
        self._response_buffer = self._response_buffer[size:]
        return chunk

    def _handle_modbus_protocol(self, req: bytes) -> bytes:
        """Обработать запрос по протоколу Modbus.

        Делегирует обработку чтения (0x03) и записи (0x06, 0x10)
        соответствующим вспомогательным методам.
        """
        addr = req[0]
        func = req[1]
        reg_addr = struct.unpack('>H', req[2:4])[0]

        if func == 0x03:
            return self._handle_modbus_read(addr, reg_addr)

        if func in (0x06, 0x10):
            return self._handle_modbus_write(addr, func, reg_addr, req)

        return b''

    def _handle_modbus_read(self, addr: int, reg_addr: int) -> bytes:
        """Сформировать ответ на запрос чтения регистров Modbus (функция 0x03)."""
        if reg_addr == 50:
            return self._pack_modbus_uint16_response(
                addr, self._mk110_outputs.get(addr, 0)
            )

        if reg_addr == 51:
            return self._pack_modbus_uint16_response(
                addr, self._mk110_inputs.get(addr, 1)
            )

        if reg_addr == 2250:
            self._pvt_temp += random.uniform(-0.2, 0.2)  # noqa: S311
            return self._pack_modbus_float_response(addr, self._pvt_temp)

        if reg_addr == 2200:
            self._pvt_hum += random.uniform(-0.5, 0.5)  # noqa: S311
            self._pvt_hum = max(0.0, min(100.0, self._pvt_hum))
            return self._pack_modbus_float_response(addr, self._pvt_hum)

        if reg_addr == 1300:
            hw_status_code = 0 if random.random() > 0.02 else 2  # noqa: S311
            if hw_status_code != 0:
                logger.warning('[MOCK] Генерирую фейковую аппаратную ошибку ПВТ-110!')
            return self._pack_modbus_uint16_response(addr, hw_status_code)

        return b''

    def _handle_modbus_write(
        self, addr: int, func: int, reg_addr: int, req: bytes
    ) -> bytes:
        """Обработать команды записи в регистры Modbus (функции 0x06 и 0x10)."""
        if func == 0x06 and reg_addr == 1400:
            cmd_val = struct.unpack('>H', req[4:6])[0]
            if cmd_val == 1:
                logger.info('[MOCK] ПВТ-110 уходит в программную перезагрузку...')
                self._pvt_temp = 24.0
                self._pvt_hum = 45.0
                return req

        elif func == 0x10 and reg_addr == 50:
            reg_count, byte_count, new_mask = struct.unpack('>HBH', req[4:9])
            if reg_count == 1 and byte_count == 2:
                self._mk110_outputs[addr] = new_mask & 0x0F
                logger.info(
                    f'[MOCK] МК110 (адрес {addr}): релейные выходы переключены в '
                    f'{self._mk110_outputs[addr]:04b} (маска={self._mk110_outputs[addr]})'
                )
                resp_no_crc = req[:6]
                return resp_no_crc + struct.pack(
                    '<H', self._calc_modbus_crc(resp_no_crc)
                )

        return b''

    def _pack_modbus_uint16_response(self, addr: int, val: int) -> bytes:
        """Упаковать 16-битное целое число (Uint16) в ответный пакет Modbus (0x03)."""
        resp_no_crc = struct.pack('>BBBH', addr, 3, 2, val)
        return resp_no_crc + struct.pack('<H', self._calc_modbus_crc(resp_no_crc))

    def _pack_modbus_float_response(self, addr: int, val: float) -> bytes:
        """Упаковать значение Float32 в ответный пакет Modbus.

        Использует порядок байт CDAB (стандарт ОВЕН).
        """
        raw_float = struct.pack('>f', val)
        cdab_float = raw_float[2:4] + raw_float[0:2]
        resp_no_crc = struct.pack('>BBB', addr, 3, 4) + cdab_float
        return resp_no_crc + struct.pack('<H', self._calc_modbus_crc(resp_no_crc))

    def _calc_modbus_crc(self, data: bytes) -> int:
        """Вычислить контрольную сумму CRC16 для Modbus."""
        crc = 0xFFFF
        for pos in data:
            crc ^= pos
            for _ in range(8):
                if (crc & 1) != 0:
                    crc >>= 1
                    crc ^= 0xA001
                else:
                    crc >>= 1
        return crc

    def _handle_owen_protocol(self, ascii_req: bytes) -> bytes:
        """Обработать запрос протокола ОВЕН.

        Инкрементирует виртуальный счетчик деталей и формирует
        валидный ASCII-пакет с BCD-данными.
        """
        bin_req = self._owen_ascii_to_bin(ascii_req)
        if len(bin_req) < 6:
            return b''

        addr_hash = bytearray(bin_req[:4])
        addr_hash[1] &= 0xEF

        self._ci8_counter += random.randint(20, 50)  # noqa: S311
        data_block = self._int_to_bcd(self._ci8_counter, length_bytes=4)

        resp_bin = addr_hash + data_block
        resp_bin += struct.pack('>H', self._calc_owen_crc(resp_bin))

        return self._owen_bin_to_ascii(resp_bin)

    def _int_to_bcd(self, val: int, length_bytes: int = 4) -> bytes:
        """Перевести целое число в двоично-десятичный формат BCD (DEC_dot0).

        Пример: 1234 превратится в байты 0x12 0x34.
        """
        s = str(val).zfill(length_bytes * 2)
        return bytes(int(s[i : i + 2], 16) for i in range(0, len(s), 2))

    def _calc_owen_crc(self, data: bytes) -> int:
        """Вычислить специфичную контрольную сумму CRC16 для протокола ОВЕН."""
        crc = 0x00
        for byte in data:
            for _ in range(8):
                if (byte ^ (crc >> 8)) & 0x80:
                    crc <<= 1
                    crc ^= 0x8F57
                else:
                    crc <<= 1
                byte <<= 1
                byte &= 0xFF
                crc &= 0xFFFF
        return crc

    def _owen_ascii_to_bin(self, ascii_data: bytes) -> bytes:
        """Распаковать тетрады (ASCII-символы G-V) обратно в бинарный вид.

        Каждые 2 ASCII-символа превращаются в 1 байт.
        """
        bin_packet = bytearray()
        for i in range(1, len(ascii_data) - 1, 2):
            h_nibble = ascii_data[i] - 0x47
            l_nibble = ascii_data[i + 1] - 0x47
            bin_packet.append((h_nibble << 4) | l_nibble)
        return bytes(bin_packet)

    def _owen_bin_to_ascii(self, bin_data: bytes) -> bytes:
        """Обернуть бинарные данные в ASCII-оболочку ОВЕН.

        Каждый байт разбивается на 2 тетрады и смещается на 0x47 (символ G).
        """
        ascii_packet = bytearray(b'#')
        for byte in bin_data:
            ascii_packet.append(((byte & 0xF0) >> 4) + 0x47)
            ascii_packet.append((byte & 0x0F) + 0x47)
        ascii_packet.append(ord('\r'))
        return bytes(ascii_packet)
