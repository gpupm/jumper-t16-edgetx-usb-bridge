"""Byte transports to the EdgeTX radio's USB serial (CDC) port.

On this PC Windows' own COM driver for the radio fails (Code 10), so the default
transport talks to the CDC data interface directly through WinUSB/libusb, as the
original bridge does. A COM-port transport is there for PCs where the driver works.

Radio and flight controller both use VID:PID 0483:5740 (STM32 virtual COM port),
so the radio is picked by its USB strings, never by VID/PID alone.
"""

from __future__ import annotations

import time
from typing import Optional

STM32_VCP = (0x0483, 0x5740)
RADIO_MANUFACTURERS = ("OpenTX", "EdgeTX")


class TransportError(RuntimeError):
    pass


class Transport:
    def write(self, data: bytes) -> None:
        raise NotImplementedError

    def read(self, timeout: float) -> bytes:
        """Return whatever arrives within `timeout` seconds (may be empty)."""
        raise NotImplementedError

    def close(self) -> None:
        pass

    def describe(self) -> str:
        return self.__class__.__name__


def _libusb_backend():
    try:
        import libusb_package

        return libusb_package.get_libusb1_backend()
    except Exception:
        return None


def find_radio_usb():
    """Return (device, product, manufacturer, serial) for the first EdgeTX radio in USB serial mode."""
    import usb.core

    backend = _libusb_backend()
    for dev in usb.core.find(find_all=True, idVendor=STM32_VCP[0], idProduct=STM32_VCP[1], backend=backend):
        try:
            product = dev.product or ""
            manufacturer = dev.manufacturer or ""
            serial = dev.serial_number or ""
        except Exception:
            # strings unreadable: interface not claimable by libusb (e.g. a flight controller on usbser)
            continue
        if manufacturer in RADIO_MANUFACTURERS or product.endswith("Serial Port") and "STM32" not in product:
            return dev, product, manufacturer, serial
    return None


class WinUsbTransport(Transport):
    """CDC data interface via WinUSB (Zadig-installed on interface 1 of the radio)."""

    def __init__(self, interface: int = 1, ep_out: int = 0x01, ep_in: int = 0x81):
        import usb.util

        found = find_radio_usb()
        if not found:
            raise TransportError(
                "EdgeTX radio not found on USB. Plug it in and choose 'USB Serial' "
                "(or set Radio Setup > USB mode to Serial)."
            )
        self.dev, self.product, self.manufacturer, self.serial = found
        self.interface, self.ep_out, self.ep_in = interface, ep_out, ep_in
        try:
            self.dev.set_configuration()
        except Exception:
            pass  # already configured (normal with WinUSB on a composite device)
        usb.util.claim_interface(self.dev, interface)
        self._usb_util = usb.util

    def write(self, data: bytes) -> None:
        for i in range(0, len(data), 64):
            self.dev.write(self.ep_out, data[i : i + 64], timeout=2000)

    def read(self, timeout: float) -> bytes:
        import usb.core

        try:
            return bytes(self.dev.read(self.ep_in, 4096, timeout=max(1, int(timeout * 1000))))
        except usb.core.USBTimeoutError:
            return b""
        except usb.core.USBError as exc:
            if "timed out" in str(exc).lower():
                return b""
            raise TransportError(f"USB read failed: {exc}") from exc

    def close(self) -> None:
        try:
            self._usb_util.release_interface(self.dev, self.interface)
            self._usb_util.dispose_resources(self.dev)
        except Exception:
            pass

    def describe(self) -> str:
        return f"WinUSB {self.manufacturer} {self.product} ({self.serial})"


class SerialTransport(Transport):
    def __init__(self, port: str, baudrate: int = 115200):
        import serial

        self.port = port
        self.ser = serial.Serial(port, baudrate, timeout=0)

    def write(self, data: bytes) -> None:
        self.ser.write(data)
        self.ser.flush()

    def read(self, timeout: float) -> bytes:
        end = time.time() + timeout
        while True:
            n = self.ser.in_waiting
            if n:
                return self.ser.read(n)
            if time.time() >= end:
                return b""
            time.sleep(0.005)

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass

    def describe(self) -> str:
        return f"serial {self.port}"


def open_radio(port: Optional[str] = None) -> Transport:
    """Open the radio: an explicit COM port if given, else WinUSB."""
    if port:
        return SerialTransport(port)
    return WinUsbTransport()
