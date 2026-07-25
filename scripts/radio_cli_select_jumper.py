import argparse
import sys
import time

import usb.core
import usb.util

VID = 0x0483
PID = 0x5740
SERIAL = "00000000001B"
PRODUCT = "Jumper T16 Serial Port"
DATA_INTERFACE = 1
EP_OUT = 0x01
EP_IN = 0x81


def find_radio():
    for dev in usb.core.find(find_all=True, idVendor=VID, idProduct=PID):
        product = serial = ""
        try:
            product = dev.product or ""
            serial = dev.serial_number or ""
        except Exception:
            pass
        if serial == SERIAL or product == PRODUCT:
            return dev
    return None


def read_available(dev, timeout_ms=300, total_ms=1500):
    end = time.time() + total_ms / 1000
    chunks = []
    while time.time() < end:
        try:
            data = dev.read(EP_IN, 512, timeout=timeout_ms)
            if data:
                chunks.append(bytes(data))
        except usb.core.USBTimeoutError:
            break
        except usb.core.USBError as exc:
            if "timed out" in str(exc).lower():
                break
            raise
    return b"".join(chunks).decode("utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    command = " ".join(args.command)

    dev = find_radio()
    if dev is None:
        print("Jumper radio not found", file=sys.stderr)
        return 1
    dev.set_configuration()
    usb.util.claim_interface(dev, DATA_INTERFACE)
    read_available(dev, timeout_ms=50, total_ms=150)
    dev.write(EP_OUT, b"\r\n", timeout=1000)
    time.sleep(0.15)
    read_available(dev, timeout_ms=50, total_ms=150)
    dev.write(EP_OUT, command.encode("ascii", errors="ignore") + b"\r\n", timeout=1000)
    time.sleep(0.25)
    print(read_available(dev, total_ms=2500))
    usb.util.release_interface(dev, DATA_INTERFACE)
    usb.util.dispose_resources(dev)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
