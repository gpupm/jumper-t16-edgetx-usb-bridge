"""Common flight-controller interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# USB IDs of flight controllers that show up as a COM port
FC_USB_IDS = {
    (0x0483, 0x5740),  # STM32 VCP (Betaflight, iNAV, many ArduPilot boards)
    (0x2E3C, 0x5740),  # AT32 VCP (newer Betaflight/iNAV boards)
    (0x1209, 0x5740),  # ArduPilot generic
    (0x1209, 0x5741),  # ArduPilot generic (bootloader/second port)
    (0x2DAE, 0x1011),  # CubePilot
    (0x26AC, 0x0011),  # Pixhawk / 3DR
}


class FcError(RuntimeError):
    pass


@dataclass
class FcStatus:
    firmware: str
    armed: bool
    arming_blockers: list[str] = field(default_factory=list)
    rx_loss: Optional[bool] = None
    rc_us: list[int] = field(default_factory=list)
    vbat_v: Optional[float] = None
    rssi: Optional[int] = None
    gps_sats: Optional[int] = None
    gps_fix: Optional[bool] = None
    extra: dict = field(default_factory=dict)


class FlightController:
    firmware = "unknown"

    def info(self) -> dict:
        raise NotImplementedError

    def status(self) -> FcStatus:
        raise NotImplementedError

    def rc_channels(self) -> list[int]:
        """Channel values the flight controller receives, in microseconds (CH1 first)."""
        raise NotImplementedError

    def rc_map(self) -> str:
        """Channel order, e.g. 'AETR1234' (roll, pitch, throttle, yaw)."""
        return "AETR1234"

    def is_armed(self) -> bool:
        return self.status().armed

    def config_dump(self) -> str:
        """Full configuration as text (for backups and diffs)."""
        raise NotImplementedError

    def cli(self, commands: list[str], save: bool = False) -> str:
        raise NotImplementedError

    def close(self) -> None:
        pass


def candidate_ports() -> list[str]:
    from serial.tools import list_ports

    ports = []
    for p in list_ports.comports():
        if p.vid is not None and (p.vid, p.pid) in FC_USB_IDS:
            ports.append(p.device)
    return ports
