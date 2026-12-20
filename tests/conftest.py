"""Fixtures: a simulated EcoDesign heat pump on a local Modbus TCP server."""

from __future__ import annotations

import asyncio
import struct

import pytest

DEVICE_ID = 3

HOLDING = {
    4: 52,
    5: 40,
    6: 10,
    7: 0,
    8: 6,
    9: 30,
    10: 18,
    11: 0,
    12: 1,
    13: 1,
    14: 10,
    15: 2,
    16: 1,
    17: 0,
    18: 60,
    19: 55,
    20: 0,
    21: 7,
    22: 0,
    23: 0,
    # 24 is not documented and deliberately missing: block reads must fall back.
    25: 1,
    26: 0,
    27: 0,
    28: 62,
    29: 1,
    30: 40,
    31: 60,
    32: 80,
    33: 7,
    103: 5,
    104: 30,
    105: 12,
    106: 0,  # Sunday 2026-12-20, numbered Sunday = 0
    107: 20,
    108: 12,
    109: 26,
}
INPUT = {
    0: 0,
    1: 1,
    **{a: 0 for a in range(2, 7)},
    7: -20,  # -2.0 °C
    8: 487,
    9: 1,
    10: 0,
    11: 0,
    12: 0,
    13: 0,
    14: 1,
    15: 600,
    16: 4 | 8192,
    17: 0,
    18: 0,
    119: 31,
}


class SimulatedHeatPump:
    """Minimal Modbus TCP server (functions 3, 4 and 6) holding the register map.

    Reading a range that contains an unknown register answers with
    exception 2 (illegal data address), like a real device would.
    """

    def __init__(self) -> None:
        self.holding_regs = dict(HOLDING)
        self.input_regs = {a: v & 0xFFFF for a, v in INPUT.items()}
        self.server: asyncio.Server | None = None
        self.port = 0
        self.requests: list[tuple[int, int, int]] = []
        self._writers: set[asyncio.StreamWriter] = set()

    def holding(self, address: int) -> int:
        return self.holding_regs[address]

    def set_input(self, address: int, value: int) -> None:
        self.input_regs[address] = value & 0xFFFF

    def _pdu(self, unit: int, pdu: bytes) -> bytes | None:
        if unit != DEVICE_ID:
            return None  # no answer, like a missing RS485 device behind a gateway
        func = pdu[0]
        if func in (3, 4):
            address, count = struct.unpack(">HH", pdu[1:5])
            self.requests.append((func, address, count))
            regs = self.holding_regs if func == 3 else self.input_regs
            if any(a not in regs for a in range(address, address + count)):
                return bytes([func | 0x80, 2])
            values = [regs[a] for a in range(address, address + count)]
            return bytes([func, 2 * count]) + struct.pack(f">{count}H", *values)
        if func == 6:
            address, value = struct.unpack(">HH", pdu[1:5])
            if address not in self.holding_regs:
                return bytes([func | 0x80, 2])
            self.holding_regs[address] = value
            return pdu[:5]
        return bytes([func | 0x80, 1])

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.add(writer)
        try:
            while True:
                header = await reader.readexactly(7)
                tid, _pid, length, unit = struct.unpack(">HHHB", header)
                pdu = await reader.readexactly(length - 1)
                answer = self._pdu(unit, pdu)
                if answer is None:
                    continue
                writer.write(struct.pack(">HHHB", tid, 0, len(answer) + 1, unit) + answer)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        assert self.server
        self.server.close()
        for writer in list(self._writers):
            writer.close()
        await self.server.wait_closed()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading the integration from custom_components."""
    yield


@pytest.fixture
async def heat_pump(socket_enabled):
    """Start a simulated heat pump."""
    sim = SimulatedHeatPump()
    await sim.start()
    yield sim
    await sim.stop()
