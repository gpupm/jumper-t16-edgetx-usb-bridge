"""MSP flight controllers: Betaflight (MSP v1) and iNAV (MSP v1 + v2).

Works with Betaflight 4.3 (the SpeedyBee F405 V3 here) and newer: everything used
here is in MSP v1, which all current Betaflight and iNAV versions still answer.
"""

from __future__ import annotations

import struct
import time
from typing import Optional

from .base import FcError, FcStatus, FlightController

MSP_API_VERSION = 1
MSP_FC_VARIANT = 2
MSP_FC_VERSION = 3
MSP_BOARD_INFO = 4
MSP_BUILD_INFO = 5
MSP_NAME = 10
MSP_RX_MAP = 64
MSP_STATUS = 101
MSP_RC = 105
MSP_RAW_GPS = 106
MSP_ANALOG = 110
MSP_BOXIDS = 119
MSP_STATUS_EX = 150
MSP2_INAV_STATUS = 0x2000

BOX_ARM = 0

# Betaflight 4.3 arming-disable flags, in bit order (names as in the CLI 'status')
BF_ARMING_FLAGS = [
    "NOGYRO", "FAILSAFE", "RXLOSS", "BADRX", "BOXFAILSAFE", "RUNAWAY", "CRASH", "THROTTLE",
    "ANGLE", "BOOTGRACE", "NOPREARM", "LOAD", "CALIB", "CLI", "CMS", "BST", "MSP", "PARALYZE",
    "GPS", "RESCUE_SW", "RPMFILTER", "REBOOT_REQD", "DSHOT_BBANG", "NO_ACC_CAL", "MOTOR_PROTO",
    "ARMSWITCH",
]


def crc8_dvb_s2(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode_v1(cmd: int, payload: bytes = b"") -> bytes:
    chk = len(payload) ^ cmd
    for b in payload:
        chk ^= b
    return b"$M<" + bytes([len(payload), cmd]) + payload + bytes([chk & 0xFF])


def encode_v2(cmd: int, payload: bytes = b"") -> bytes:
    body = struct.pack("<BHH", 0, cmd, len(payload)) + payload
    return b"$X<" + body + bytes([crc8_dvb_s2(body)])


class MspParser:
    """Incremental decoder for MSP v1/v2 responses."""

    def __init__(self):
        self.buf = b""

    def feed(self, data: bytes) -> list[tuple[int, bytes, bool]]:
        """Returns (cmd, payload, is_error) for every complete frame."""
        self.buf += data
        out = []
        while True:
            start = self.buf.find(b"$")
            if start < 0:
                self.buf = b""
                return out
            self.buf = self.buf[start:]
            if len(self.buf) < 3:
                return out
            kind, direction = self.buf[1:2], self.buf[2:3]
            if kind == b"M" and direction in (b">", b"!"):
                if len(self.buf) < 6:
                    return out
                size, cmd = self.buf[3], self.buf[4]
                if len(self.buf) < 6 + size:
                    return out
                payload = self.buf[5 : 5 + size]
                chk = size ^ cmd
                for b in payload:
                    chk ^= b
                ok = (chk & 0xFF) == self.buf[5 + size]
                self.buf = self.buf[6 + size :]
                if ok:
                    out.append((cmd, payload, direction == b"!"))
            elif kind == b"X" and direction in (b">", b"!"):
                if len(self.buf) < 9:
                    return out
                _flag, cmd, size = struct.unpack("<BHH", self.buf[3:8])
                if len(self.buf) < 9 + size:
                    return out
                body = self.buf[3 : 8 + size]
                ok = crc8_dvb_s2(body) == self.buf[8 + size]
                payload = self.buf[8 : 8 + size]
                self.buf = self.buf[9 + size :]
                if ok:
                    out.append((cmd, payload, direction == b"!"))
            else:
                self.buf = self.buf[1:]


def _open_serial(port: str):
    import serial

    try:
        return serial.Serial(port, 115200, timeout=0)
    except serial.SerialException as exc:
        if "denied" in str(exc).lower() or "zugriff" in str(exc).lower():
            raise FcError(f"{port} is in use (close or disconnect Betaflight Configurator)") from exc
        raise


def probe_msp(port: str, timeout: float = 0.8) -> Optional[str]:
    """Return the 4-letter firmware variant (BTFL, INAV, ...) if the port answers MSP."""
    ser = _open_serial(port)
    try:
        ser.reset_input_buffer()
        ser.write(encode_v1(MSP_FC_VARIANT))
        parser = MspParser()
        end = time.time() + timeout
        while time.time() < end:
            data = ser.read(ser.in_waiting or 1)
            for cmd, payload, err in parser.feed(data):
                if cmd == MSP_FC_VARIANT and not err:
                    return payload[:4].decode("ascii", errors="replace")
            time.sleep(0.01)
        return None
    finally:
        ser.close()


class MspFlightController(FlightController):
    def __init__(self, port: str, variant: str):
        self.port = port
        self.variant = variant
        self.firmware = {"BTFL": "betaflight", "INAV": "inav"}.get(variant, variant.lower())
        self.ser = _open_serial(port)
        self.parser = MspParser()
        self._box_ids: Optional[list[int]] = None
        self._version: Optional[str] = None

    @classmethod
    def open(cls, port: str, variant: str) -> "MspFlightController":
        return cls(port, variant)

    # ---------------------------------------------------------------- MSP
    def request(self, cmd: int, payload: bytes = b"", timeout: float = 1.0) -> bytes:
        frame = encode_v2(cmd, payload) if cmd > 255 else encode_v1(cmd, payload)
        for _attempt in range(2):
            self.ser.write(frame)
            end = time.time() + timeout
            while time.time() < end:
                data = self.ser.read(self.ser.in_waiting or 1)
                for rcmd, rpayload, err in self.parser.feed(data):
                    if rcmd == cmd:
                        if err:
                            raise FcError(f"MSP command {cmd} not supported by this firmware")
                        return rpayload
                if not data:
                    time.sleep(0.005)
        raise FcError(f"no MSP answer to command {cmd} on {self.port}")

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    # ---------------------------------------------------------------- info
    def version(self) -> str:
        if not self._version:
            v = self.request(MSP_FC_VERSION)
            self._version = f"{v[0]}.{v[1]}.{v[2]}"
        return self._version

    def info(self) -> dict:
        api = self.request(MSP_API_VERSION)
        board = self.request(MSP_BOARD_INFO)
        out = {
            "firmware": self.firmware,
            "variant": self.variant,
            "version": self.version(),
            "msp_api": f"{api[1]}.{api[2]}",
            "board": board[:4].decode("ascii", errors="replace"),
            "port": self.port,
        }
        # board info v2: ..., target name length + name
        try:
            n = board[8]
            out["target"] = board[9 : 9 + n].decode("ascii", errors="replace")
        except IndexError:
            pass
        try:
            out["craft_name"] = self.request(MSP_NAME).decode("utf-8", errors="replace")
        except FcError:
            pass
        return out

    def box_ids(self) -> list[int]:
        if self._box_ids is None:
            self._box_ids = list(self.request(MSP_BOXIDS))
        return self._box_ids

    def rc_channels(self) -> list[int]:
        """Values per function: roll, pitch, yaw, throttle, aux1, ... (Betaflight order)."""
        raw = self.request(MSP_RC)
        return list(struct.unpack("<%dH" % (len(raw) // 2), raw[: len(raw) // 2 * 2]))

    def rc_map(self) -> str:
        rcmap = self.request(MSP_RX_MAP)
        letters = "AERT1234"  # functions: roll, pitch, yaw, throttle, aux1..4
        out = [" "] * len(rcmap)
        for function, channel in enumerate(rcmap):
            if channel < len(out) and function < len(letters):
                out[channel] = letters[function]
        return "".join(out)

    def status(self) -> FcStatus:
        st = self.request(MSP_STATUS_EX if self.variant == "BTFL" else MSP_STATUS)
        mode_flags = struct.unpack_from("<I", st, 6)[0]
        boxes = self.box_ids()
        armed = BOX_ARM in boxes and bool(mode_flags & (1 << boxes.index(BOX_ARM)))

        blockers: list[str] = []
        extra: dict = {}
        if self.variant == "BTFL":
            # cycle(2) i2c(2) sensors(2) modes(4) pidprof(1) load(2) pidcount(1) rateprof(1) n(1) extra[n]
            n_extra = st[15]
            off = 16 + n_extra
            n_flags = st[off]
            flags = struct.unpack_from("<I", st, off + 1)[0]
            blockers = [
                BF_ARMING_FLAGS[i] if i < len(BF_ARMING_FLAGS) else f"FLAG{i}"
                for i in range(min(n_flags, 32))
                if flags & (1 << i)
            ]
            extra["arming_flags_raw"] = f"0x{flags:08x}"
            extra["cpu_load_pct"] = struct.unpack_from("<H", st, 11)[0]
        elif self.variant == "INAV":
            try:
                inav = self.request(MSP2_INAV_STATUS)
                extra["arming_flags_raw"] = f"0x{struct.unpack_from('<I', inav, 9)[0]:08x}"
                extra["note"] = "iNAV arming-flag names are not decoded yet"
            except FcError:
                pass

        analog = self.request(MSP_ANALOG)
        vbat = analog[0] / 10.0
        if len(analog) >= 9:
            vbat = struct.unpack_from("<H", analog, 7)[0] / 100.0
        rssi = struct.unpack_from("<H", analog, 3)[0]

        gps_sats = gps_fix = None
        try:
            g = self.request(MSP_RAW_GPS, timeout=0.5)
            gps_fix, gps_sats = bool(g[0]), g[1]
        except FcError:
            pass

        return FcStatus(
            firmware=f"{self.firmware} {self.version()}",
            armed=armed,
            arming_blockers=blockers,
            rx_loss=("RXLOSS" in blockers or "FAILSAFE" in blockers) if self.variant == "BTFL" else None,
            rc_us=self.rc_channels(),
            vbat_v=vbat,
            rssi=rssi,
            gps_sats=gps_sats,
            gps_fix=gps_fix,
            extra=extra,
        )

    # ----------------------------------------------------------------- CLI
    def _cli_read(self, idle: float = 0.4, total: float = 15.0) -> str:
        out = b""
        end = time.time() + total
        last = time.time()
        while time.time() < end:
            data = self.ser.read(self.ser.in_waiting or 1)
            if data:
                out += data
                last = time.time()
                if out.endswith(b"\r\n# ") or out.endswith(b"\n# "):
                    break
            elif time.time() - last > idle and out:
                break
            else:
                time.sleep(0.01)
        return out.decode("utf-8", errors="replace")

    def cli(self, commands: list[str], save: bool = False) -> str:
        """Run CLI commands. Leaving the CLI reboots the board: 'save' stores, 'exit' discards."""
        self.ser.reset_input_buffer()
        self.ser.write(b"#\r\n")
        log = [self._cli_read(total=3)]
        for c in commands:
            self.ser.write(c.encode("ascii") + b"\r\n")
            log.append(self._cli_read())
        self.ser.write(b"save\r\n" if save else b"exit\r\n")
        log.append(self._cli_read(total=3))
        self.close()  # the board reboots and re-enumerates
        self._box_ids = None
        return "".join(log)

    def config_dump(self) -> str:
        cmd = "diff all" if self.variant == "BTFL" else "diff"
        return self.cli([cmd], save=False)
