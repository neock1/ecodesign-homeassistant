"""Small async Modbus client for EcoDesign heat pumps."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from pymodbus import FramerType
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from .const import (
    DEFAULT_TIMEOUT,
    FRAMER_RTU_OVER_TCP,
    HOLDING_REGISTERS,
    INPUT_REGISTERS,
    SIGNED_INPUT_REGISTERS,
)

_LOGGER = logging.getLogger(__name__)

# Blocks that are read in one request each: (start, count)
HOLDING_BLOCKS: tuple[tuple[int, int], ...] = ((4, 30),)
CLOCK_BLOCK: tuple[int, int] = (103, 7)
INPUT_BLOCKS: tuple[tuple[int, int], ...] = ((0, 19), (119, 1))


class EcodesignError(Exception):
    """Raised when the heat pump cannot be reached or answers with an error."""


@dataclass
class EcodesignData:
    """Snapshot of all registers read from the device."""

    holding: dict[int, int] = field(default_factory=dict)
    input: dict[int, int] = field(default_factory=dict)
    # Seconds the device clock is ahead (+) or behind (-), from the last clock read.
    clock_drift: int | None = None


def _to_signed(value: int) -> int:
    return value - 0x10000 if value >= 0x8000 else value


class EcodesignClient:
    """Read and write the EcoDesign register map over Modbus TCP."""

    def __init__(
        self,
        host: str,
        port: int,
        device_id: int,
        framer: str,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the client."""
        self.host = host
        self.port = port
        self.device_id = device_id
        self._client = AsyncModbusTcpClient(
            host,
            port=port,
            framer=FramerType.RTU if framer == FRAMER_RTU_OVER_TCP else FramerType.SOCKET,
            timeout=timeout,
            retries=2,
        )
        self._lock = asyncio.Lock()
        # Blocks that the device refused as a whole and that are read
        # register by register from then on.
        self._split_blocks: set[tuple[str, int]] = set()

    async def _ensure_connected(self) -> None:
        if self._client.connected:
            return
        if not await self._client.connect():
            raise EcodesignError(f"Cannot connect to {self.host}:{self.port}")

    async def close(self) -> None:
        """Close the connection."""
        self._client.close()

    async def _read(self, kind: str, address: int, count: int) -> list[int] | None:
        func = (
            self._client.read_holding_registers
            if kind == "holding"
            else self._client.read_input_registers
        )
        try:
            result = await func(address, count=count, device_id=self.device_id)
        except ModbusException as err:
            raise EcodesignError(f"Reading {kind} {address}: {err}") from err
        if result.isError():
            return None
        return list(result.registers)

    async def _read_block(
        self, kind: str, start: int, count: int, known: frozenset[int]
    ) -> dict[int, int]:
        values: dict[int, int] = {}
        if (kind, start) not in self._split_blocks:
            regs = await self._read(kind, start, count)
            if regs is not None:
                for offset, value in enumerate(regs):
                    if start + offset in known:
                        values[start + offset] = value
                return values
            _LOGGER.debug(
                "Device refused %s block %s+%s, reading registers one by one",
                kind,
                start,
                count,
            )
            self._split_blocks.add((kind, start))
        for address in range(start, start + count):
            if address not in known:
                continue
            regs = await self._read(kind, address, 1)
            if regs:
                values[address] = regs[0]
        return values

    async def async_read_all(self, read_clock: bool = True) -> EcodesignData:
        """Read all known registers; the clock registers only if read_clock is set."""
        async with self._lock:
            await self._ensure_connected()
            data = EcodesignData()
            blocks = (*HOLDING_BLOCKS, CLOCK_BLOCK) if read_clock else HOLDING_BLOCKS
            for start, count in blocks:
                data.holding.update(
                    await self._read_block("holding", start, count, HOLDING_REGISTERS)
                )
            for start, count in INPUT_BLOCKS:
                data.input.update(await self._read_block("input", start, count, INPUT_REGISTERS))
        for address in SIGNED_INPUT_REGISTERS:
            if address in data.input:
                data.input[address] = _to_signed(data.input[address])
        if not data.holding and not data.input:
            raise EcodesignError("Device answered no register")
        return data

    async def async_read_firmware(self) -> int:
        """Read the firmware register; used to validate the connection."""
        async with self._lock:
            await self._ensure_connected()
            regs = await self._read("input", 119, 1)
        if not regs:
            raise EcodesignError("Device did not answer the firmware register")
        return regs[0]

    async def async_write(self, address: int, value: int) -> None:
        """Write a single holding register (function 6)."""
        async with self._lock:
            await self._ensure_connected()
            try:
                result = await self._client.write_register(
                    address, int(value) & 0xFFFF, device_id=self.device_id
                )
            except ModbusException as err:
                raise EcodesignError(f"Writing {address}: {err}") from err
            if result.isError():
                raise EcodesignError(
                    f"Device refused writing {value} to register {address}. "
                    "Is 'ModbusAllowWrite' enabled on the device?"
                )
