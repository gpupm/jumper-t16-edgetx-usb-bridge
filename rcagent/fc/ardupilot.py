"""ArduPilot over MAVLink (USB). Prepared for later use: read-only status and parameters."""

from __future__ import annotations

import time

from .base import FcError, FcStatus, FlightController

MAV_MODE_FLAG_SAFETY_ARMED = 128


class ArduPilot(FlightController):
    firmware = "ardupilot"

    def __init__(self, port: str, baud: int = 115200):
        from pymavlink import mavutil

        self.port = port
        self.m = mavutil.mavlink_connection(port, baud=baud)
        hb = self.m.wait_heartbeat(timeout=5)
        if not hb:
            raise FcError(f"no MAVLink heartbeat on {port}")
        self._hb = hb
        # ask for RC_CHANNELS (65), SYS_STATUS (1), GPS_RAW_INT (24) at 5 Hz
        for msg_id in (65, 1, 24):
            self.m.mav.command_long_send(self.m.target_system, self.m.target_component, 511, 0, msg_id, 200000, 0, 0, 0, 0, 0)

    @staticmethod
    def probe(port: str) -> bool:
        from pymavlink import mavutil

        m = mavutil.mavlink_connection(port, baud=115200)
        try:
            return m.wait_heartbeat(timeout=2) is not None
        finally:
            m.close()

    def _latest(self, name: str, timeout: float = 2.0):
        msg = self.m.recv_match(type=name, blocking=True, timeout=timeout)
        return msg

    def info(self) -> dict:
        ver = self.m.recv_match(type="AUTOPILOT_VERSION", blocking=True, timeout=1)
        return {
            "firmware": "ardupilot",
            "port": self.port,
            "vehicle_type": self._hb.type,
            "autopilot": self._hb.autopilot,
            "version": getattr(ver, "flight_sw_version", None),
        }

    def rc_channels(self) -> list[int]:
        rc = self._latest("RC_CHANNELS")
        if not rc:
            raise FcError("no RC_CHANNELS from ArduPilot")
        return [getattr(rc, f"chan{i}_raw") for i in range(1, min(rc.chancount, 18) + 1)]

    def rc_map(self) -> str:
        return "AETR1234"  # ArduPilot uses RCMAP_* parameters; default roll, pitch, throttle, yaw

    def status(self) -> FcStatus:
        hb = self._latest("HEARTBEAT") or self._hb
        sys = self._latest("SYS_STATUS", 1.0)
        gps = self._latest("GPS_RAW_INT", 1.0)
        rc = []
        try:
            rc = self.rc_channels()
        except FcError:
            pass
        return FcStatus(
            firmware="ardupilot",
            armed=bool(hb.base_mode & MAV_MODE_FLAG_SAFETY_ARMED),
            rc_us=rc,
            vbat_v=(sys.voltage_battery / 1000.0) if sys else None,
            gps_sats=gps.satellites_visible if gps else None,
            gps_fix=(gps.fix_type >= 3) if gps else None,
        )

    def config_dump(self) -> str:
        self.m.param_fetch_all()
        params = {}
        end = time.time() + 30
        while time.time() < end:
            p = self.m.recv_match(type="PARAM_VALUE", blocking=True, timeout=2)
            if not p:
                break
            params[p.param_id] = p.param_value
            if len(params) >= p.param_count:
                break
        return "\n".join(f"{k} {v}" for k, v in sorted(params.items()))

    def cli(self, commands: list[str], save: bool = False) -> str:
        """'get NAME' / 'set NAME VALUE' on parameters (ArduPilot has no text CLI)."""
        out = []
        for c in commands:
            parts = c.split()
            if len(parts) == 2 and parts[0] == "get":
                self.m.param_fetch_one(parts[1])
                p = self.m.recv_match(type="PARAM_VALUE", blocking=True, timeout=2)
                out.append(f"{parts[1]} = {p.param_value if p else '?'}")
            elif len(parts) == 3 and parts[0] == "set":
                self.m.param_set_send(parts[1], float(parts[2]))
                out.append(f"set {parts[1]} {parts[2]}")
            else:
                out.append(f"unsupported: {c}")
        return "\n".join(out)

    def close(self) -> None:
        try:
            self.m.close()
        except Exception:
            pass
