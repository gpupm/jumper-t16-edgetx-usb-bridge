"""ExpressLRS / CRSF parameter protocol, tunnelled through the radio (agent mode `crsf`/`crsfrx`).

This is what the ExpressLRS Lua script does on the radio screen, done from the PC:
device discovery (0x28/0x29), parameter read (0x2C/0x2B), parameter write (0x2D),
and the status line "0/50 C Model Mismatch" (0x2D field 0 -> 0x2E).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from .radio import Radio

PING_DEVICES = 0x28
DEVICE_INFO = 0x29
PARAM_ENTRY = 0x2B
PARAM_READ = 0x2C
PARAM_WRITE = 0x2D
ELRS_STATUS = 0x2E

ADDR_BROADCAST = 0x00
ADDR_RADIO = 0xEA
ADDR_RX = 0xEC
ADDR_TX = 0xEE
ADDR_HANDSET = 0xEF  # the ELRS Lua's own address

TYPES = {
    0: "uint8", 1: "int8", 2: "uint16", 3: "int16", 4: "uint32", 5: "int32",
    8: "float", 9: "select", 10: "string", 11: "folder", 12: "info", 13: "command",
}

COMMAND_STATUS = {0: "ready", 1: "start", 2: "progress", 3: "confirm_needed", 4: "confirm", 5: "cancel", 6: "poll"}


def _cstr(data: bytes, offset: int) -> tuple[str, int]:
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode("utf-8", errors="replace"), end + 1


def _int(data: bytes, offset: int, size: int, signed: bool) -> int:
    return int.from_bytes(data[offset : offset + size], "big", signed=signed)


@dataclass
class Device:
    address: int
    name: str
    serial: str
    hw_version: int
    sw_version: str
    field_count: int
    param_version: int

    @property
    def role(self) -> str:
        return {ADDR_TX: "tx", ADDR_RX: "rx"}.get(self.address, f"0x{self.address:02x}")


@dataclass
class Param:
    id: int
    parent: int
    type: str
    hidden: bool
    name: str
    value: object = None
    options: list[str] = field(default_factory=list)
    min: Optional[float] = None
    max: Optional[float] = None
    unit: str = ""
    info: str = ""
    raw_type: int = 0

    def display(self) -> str:
        if self.type == "select" and isinstance(self.value, int) and 0 <= self.value < len(self.options):
            return self.options[self.value]
        if self.type == "command":
            return f"[{self.info or COMMAND_STATUS.get(self.value, self.value)}]"
        return f"{self.value}{(' ' + self.unit) if self.unit else ''}"


def parse_device_info(payload: bytes) -> Device:
    # payload: dest, origin, name\0, serial(4), hw(4), sw(4), field_count, param_version
    origin = payload[1]
    name, off = _cstr(payload, 2)
    serial = payload[off : off + 4].decode("ascii", errors="replace")
    hw = _int(payload, off + 4, 4, False)
    sw = payload[off + 8 : off + 12]
    count = payload[off + 12] if len(payload) > off + 12 else 0
    pver = payload[off + 13] if len(payload) > off + 13 else 0
    return Device(origin, name, serial, hw, f"{sw[1]}.{sw[2]}.{sw[3]}" if len(sw) == 4 else "?", count, pver)


def parse_param(field_id: int, data: bytes) -> Param:
    """data = concatenated chunk bodies: parent, type, name\\0, type-specific."""
    parent, raw_type = data[0], data[1]
    t = raw_type & 0x7F
    name, off = _cstr(data, 2)
    p = Param(field_id, parent, TYPES.get(t, f"type{t}"), bool(raw_type & 0x80), name, raw_type=t)
    try:
        if t in (0, 1, 2, 3, 4, 5):
            size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4}[t]
            signed = t in (1, 3, 5)
            p.value = _int(data, off, size, signed)
            p.min = _int(data, off + size, size, signed)
            p.max = _int(data, off + 2 * size, size, signed)
            p.unit, _ = _cstr(data, off + 4 * size)
        elif t == 8:
            prec = data[off + 16]
            scale = 10 ** prec
            p.value = _int(data, off, 4, True) / scale
            p.min = _int(data, off + 4, 4, True) / scale
            p.max = _int(data, off + 8, 4, True) / scale
            p.unit, _ = _cstr(data, off + 21)
        elif t == 9:
            opts, off2 = _cstr(data, off)
            p.options = opts.split(";")
            p.value = data[off2]
            p.min, p.max = data[off2 + 1], data[off2 + 2]
            p.unit, _ = _cstr(data, off2 + 4)
        elif t in (10, 12):
            p.value, _ = _cstr(data, off)
        elif t == 13:
            p.value = data[off]
            p.info, _ = _cstr(data, off + 2)
    except IndexError:
        pass  # truncated entry: keep what was parsed
    return p


@dataclass
class Status:
    bad_packets: int
    good_packets: int
    flags: int
    message: str

    @property
    def connected(self) -> bool:
        return bool(self.flags & 0x01)

    @property
    def header(self) -> str:
        """The text the ELRS Lua shows at the top, e.g. '0/50 C Model Mismatch'."""
        return f"{self.bad_packets}/{self.good_packets} {'C' if self.connected else '-'} {self.message}".strip()


class Elrs:
    def __init__(self, radio: Radio):
        self.radio = radio

    # ------------------------------------------------------------- helpers
    def _flush(self) -> None:
        for _ in range(20):
            if not self.radio.crsf_receive(32):
                return

    def _wait(self, frame_type: int, match, timeout: float) -> Optional[bytes]:
        end = time.time() + timeout
        while time.time() < end:
            for f in self.radio.crsf_receive(16):
                if f and f[0] == frame_type and match(f[1:]):
                    return f[1:]
            time.sleep(0.03)
        return None

    # -------------------------------------------------------------- public
    def devices(self, timeout: float = 1.5) -> list[Device]:
        self._flush()
        self.radio.crsf_send(PING_DEVICES, bytes([ADDR_BROADCAST, ADDR_RADIO]))
        found: dict[int, Device] = {}
        end = time.time() + timeout
        while time.time() < end:
            for f in self.radio.crsf_receive(16):
                if f and f[0] == DEVICE_INFO:
                    dev = parse_device_info(f[1:])
                    found[dev.address] = dev
            time.sleep(0.05)
        return sorted(found.values(), key=lambda d: d.address != ADDR_TX)

    def read_param(self, device: int, field_id: int, retries: int = 3) -> Optional[Param]:
        data = b""
        chunk = 0
        while True:
            body = None
            for _ in range(retries):
                self.radio.crsf_send(PARAM_READ, bytes([device, ADDR_HANDSET, field_id, chunk]))
                body = self._wait(PARAM_ENTRY, lambda p: len(p) > 3 and p[1] == device and p[2] == field_id, 1.0)
                if body:
                    break
            if not body:
                return None
            remaining = body[3]
            data += body[4:]
            if remaining == 0:
                return parse_param(field_id, data)
            chunk += 1

    def params(self, device: int = ADDR_TX, count: Optional[int] = None) -> list[Param]:
        if count is None:
            dev = next((d for d in self.devices() if d.address == device), None)
            if not dev:
                raise RuntimeError(f"no ExpressLRS device 0x{device:02x} answered")
            count = dev.field_count
        self._flush()
        out = []
        for fid in range(1, count + 1):
            p = self.read_param(device, fid)
            if p:
                out.append(p)
        return out

    def find(self, params: list[Param], name: str) -> Optional[Param]:
        low = name.lower()
        return next((p for p in params if p.name.lower() == low), None) or next(
            (p for p in params if low in p.name.lower()), None
        )

    def write_param(self, device: int, param: Param, value) -> Optional[Param]:
        """Write a value (option text or number) and read the parameter back."""
        if param.type == "select":
            if isinstance(value, str):
                idx = next((i for i, o in enumerate(param.options) if o.lower() == value.lower()), None)
                if idx is None:
                    raise ValueError(f"{param.name}: '{value}' not in {param.options}")
                value = idx
            payload = bytes([value])
        elif param.type in ("uint8", "int8"):
            payload = int(value).to_bytes(1, "big", signed=param.type == "int8")
        elif param.type in ("uint16", "int16"):
            payload = int(value).to_bytes(2, "big", signed=param.type == "int16")
        elif param.type == "command":
            payload = bytes([int(value)])
        else:
            raise ValueError(f"{param.name}: writing type {param.type} is not supported")
        self._flush()
        self.radio.crsf_send(PARAM_WRITE, bytes([device, ADDR_HANDSET, param.id]) + payload)
        time.sleep(0.3)
        return self.read_param(device, param.id)

    def status(self, device: int = ADDR_TX, timeout: float = 1.5) -> Optional[Status]:
        self._flush()
        self.radio.crsf_send(PARAM_WRITE, bytes([device, ADDR_HANDSET, 0x00, 0x00]))
        body = self._wait(ELRS_STATUS, lambda p: len(p) >= 6 and p[1] == device, timeout)
        if not body:
            return None
        msg, _ = _cstr(body, 6)
        return Status(body[2], (body[3] << 8) | body[4], body[5], msg)
