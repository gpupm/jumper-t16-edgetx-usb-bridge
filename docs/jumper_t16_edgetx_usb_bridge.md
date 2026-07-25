# Jumper T16 EdgeTX USB bridge notes

This documents the working live-control path created for the Jumper T16 Pro Hall after the Windows COM driver failed.

## Hardware / firmware state

- Radio: Jumper T16 Pro Hall
- Current firmware target: EdgeTX `t16`
- Observed EdgeTX version on SD card: `2.12.2`
- USB serial device:
  - VID: `0483`
  - PID: `5740`
  - Product string: `Jumper T16 Serial Port`
  - Serial: `00000000001B`

## Original failure

When the radio was connected in EdgeTX `Serial` USB mode, Windows created two USB interfaces:

- `USB\VID_0483&PID_5740&MI_00`
  - Friendly name: `USB Serial Device (COM3)`
  - Driver: Microsoft `usbser`
  - Status: failed, Code 10 / `CM_PROB_FAILED_START`
- `USB\VID_0483&PID_5740&MI_01`
  - Friendly name: `Jumper T16 Serial Port`
  - Status: failed, Code 28 / no driver

Result: `COM3` appeared in Device Manager but was not usable. Python/Windows serial APIs reported no usable COM port.

## What fixed access

Windows' broken COM path was bypassed.

Using Zadig, only this exact interface was changed:

```text
Jumper T16 Serial Port (Interface 1)
USB ID: 0483 5740 01
Old driver: (NONE)
New driver: WinUSB
Installed INF observed: oem216.inf
```

After that, Interface 1 became:

```text
Class: USBDevice
Service: WinUSB
Status: OK
```

The Microsoft `usbser` interface may still show as broken. That is expected for this workaround; the bridge talks directly to the WinUSB CDC data interface instead of using COM3.

## Python/MSYS dependencies

The working Python is:

```text
C:\msys64\ucrt64\bin\python.exe
```

Installed packages:

```powershell
C:\msys64\usr\bin\pacman.exe -Sy --noconfirm mingw-w64-ucrt-x86_64-python-pip mingw-w64-ucrt-x86_64-python-pyusb mingw-w64-ucrt-x86_64-libusb
```

Important note: on this PC, MSYS Python itself was still 3.12 while the package manager installed PyUSB into the Python 3.14 site-packages directory. The launcher script therefore sets:

```text
PYTHONPATH=C:\msys64\ucrt64\lib\python3.14\site-packages
PATH=C:\msys64\ucrt64\bin;%PATH%
```

## Scripts

### Probe USB device

```powershell
python scripts\probe_jumper_usb.py
```

Expected useful output includes:

```text
devices 1
manufacturer OpenTX
product Jumper T16 Serial Port
serial_number 00000000001B
intf 1 ... CDC Data
ep 0x1  Bulk OUT
ep 0x81 Bulk IN
```

### Send an EdgeTX CLI command

Use the wrapper:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 help
```

or directly:

```powershell
$env:PYTHONPATH='C:\msys64\ucrt64\lib\python3.14\site-packages'
$env:PATH='C:\msys64\ucrt64\bin;' + $env:PATH
python scripts\edgetx_usb_cli.py help
```

The bridge uses:

- Data interface: `1`
- OUT endpoint: `0x01`
- IN endpoint: `0x81`

## Confirmed working commands

Help:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 help
```

Beep test:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 beep 1200 100
```

Set radio RTC/time:

```powershell
$now = Get-Date
$cmd = 'set rtc {0:yyyy} {0:MM} {0:dd} {0:HH} {0:mm} {0:ss}' -f $now
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 $cmd
```

EdgeTX accepted this successfully during setup:

```text
set rtc 2026 07 25 02 20 31
```

## Radio-side setting required

The radio SD card config must have the VCP port set to CLI.

Observed working config in `RADIO/radio.yml`:

```yaml
USBMode: 0
serialPort:
   VCP:
      mode: CLI
```

If the bridge can write USB packets but the radio does not answer, reconnect in `Storage` mode and check this file. After changing it, safely eject the SD card, restart the radio, reconnect USB, and select `Serial`.

## Zadig steps if the driver is lost

1. Connect the radio and choose EdgeTX `Serial` USB mode.
2. Open Zadig as Administrator.
3. In `Options`, enable `List All Devices` if the radio is not visible.
4. Select exactly:

   ```text
   Jumper T16 Serial Port (Interface 1)
   USB ID: 0483 5740 01
   ```

5. Select driver:

   ```text
   WinUSB
   ```

6. Click `Install Driver` or `Replace Driver`.
7. Do not select keyboard, mouse, hub, composite parent, DFU bootloader, or other USB devices.

## Rollback

If WinUSB must be removed later:

1. Open Device Manager.
2. Find `Jumper T16 Serial Port` under USB devices.
3. Uninstall device.
4. If offered, tick `Delete the driver software for this device`.
5. Or remove the observed INF with admin rights:

   ```powershell
   pnputil /delete-driver oem216.inf /uninstall /force
   ```

Only do this for the Jumper T16 WinUSB driver, not unrelated USB devices.

## Known limitation

This does not repair the normal Windows `COM3` path. It bypasses it. The useful result is that Codex/scripts can still send live EdgeTX CLI commands through WinUSB.

