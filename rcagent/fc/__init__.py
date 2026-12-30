"""Flight controllers. connect() finds the board and returns the right backend.

All backends implement fc.base.FlightController, so tools and the chain check work
the same for Betaflight, iNAV and ArduPilot.
"""

from __future__ import annotations

from typing import Optional

from .base import FlightController, FcError, candidate_ports


def connect(port: Optional[str] = None) -> FlightController:
    from .ardupilot import ArduPilot
    from .msp import MspFlightController, probe_msp

    ports = [port] if port else candidate_ports()
    if not ports:
        raise FcError("no flight controller COM port found (plug it in by USB)")
    errors = []
    for p in ports:
        try:
            variant = probe_msp(p)
            if variant:
                return MspFlightController.open(p, variant)
        except Exception as exc:  # port busy (e.g. Configurator), not MSP, ...
            errors.append(f"{p}: {exc}")
        try:
            if ArduPilot.probe(p):
                return ArduPilot(p)
        except Exception as exc:
            errors.append(f"{p} (mavlink): {exc}")
    raise FcError("no flight controller answered on " + ", ".join(ports) + ("; " + "; ".join(errors) if errors else ""))


__all__ = ["connect", "FlightController", "FcError"]
