import argparse
import sys
import time

import usb.core
import usb.util

VID = 0x0483
PID = 0x5740
DATA_INTERFACE = 1
EP_OUT = 0x01
EP_IN = 0x81


def open_device():
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    if dev is None:
        raise RuntimeError("Jumper/EdgeTX USB serial device not found (VID_0483 PID_5740).")

    dev.set_configuration()

    try:
        if dev.is_kernel_driver_active(DATA_INTERFACE):
            dev.detach_kernel_driver(DATA_INTERFACE)
    except (NotImplementedError, usb.core.USBError):
        pass

    usb.util.claim_interface(dev, DATA_INTERFACE)

    # CDC ACM setup. These requests are usually handled by interface 0, but on
    # this Windows workaround the data interface is accessed through WinUSB.
    # Failures are non-fatal because EdgeTX often accepts bulk data anyway.
    try:
        # SET_LINE_CODING: 115200 8N1
        dev.ctrl_transfer(0x21, 0x20, 0, 0, bytes([0x00, 0xC2, 0x01, 0x00, 0, 0, 8]))
    except Exception:
        pass
    try:
        # SET_CONTROL_LINE_STATE: DTR + RTS
        dev.ctrl_transfer(0x21, 0x22, 0x03, 0, None)
    except Exception:
        pass

    return dev


def read_available(dev, timeout_ms=300, total_ms=1500):
    end = time.time() + total_ms / 1000
    chunks = []
    while time.time() < end:
        try:
            data = dev.read(EP_IN, 64, timeout=timeout_ms)
            if data:
                chunks.append(bytes(data))
        except usb.core.USBTimeoutError:
            break
        except usb.core.USBError as exc:
            # Timeout is backend-specific on Windows; keep the message useful.
            if "timed out" in str(exc).lower():
                break
            raise
    return b"".join(chunks).decode("utf-8", errors="replace")


def send_command(dev, command):
    # Drain stale output from previous invocations, wake a CLI prompt, then send
    # the command with CRLF.
    read_available(dev, timeout_ms=50, total_ms=150)
    dev.write(EP_OUT, b"\r\n", timeout=1000)
    time.sleep(0.15)
    read_available(dev, timeout_ms=50, total_ms=150)
    dev.write(EP_OUT, command.encode("ascii", errors="ignore") + b"\r\n", timeout=1000)
    time.sleep(0.2)
    return read_available(dev, total_ms=2000)


def main():
    parser = argparse.ArgumentParser(description="Talk to EdgeTX CLI over WinUSB CDC data interface.")
    parser.add_argument("command", nargs="*", help="CLI command, e.g. get rtc")
    args = parser.parse_args()
    command = " ".join(args.command) if args.command else "help"

    dev = open_device()
    try:
        print(send_command(dev, command))
    finally:
        try:
            usb.util.release_interface(dev, DATA_INTERFACE)
        except Exception:
            pass
        usb.util.dispose_resources(dev)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
