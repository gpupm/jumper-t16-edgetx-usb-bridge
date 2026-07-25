# Jumper T16 EdgeTX USB Bridge

Small Windows helper for talking to the EdgeTX CLI on a Jumper T16 / T16 Pro Hall when Windows creates a broken COM port.

The original issue was that Windows showed a fake/broken `USB Serial Device (COM3)` with Code 10 and a second `Jumper T16 Serial Port` interface with Code 28. The workaround binds WinUSB to the exact Jumper CDC data interface and sends EdgeTX CLI commands directly.

Read the full notes here:

- `docs/jumper_t16_edgetx_usb_bridge.md`

## Quick use

Radio must be connected in EdgeTX `Serial` USB mode, and the radio-side VCP port must be set to `CLI`.

Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 help
```

Set radio time/date:

```powershell
$now = Get-Date
$cmd = 'set rtc {0:yyyy} {0:MM} {0:dd} {0:HH} {0:mm} {0:ss}' -f $now
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\edgetx_usb_cli.ps1 $cmd
```

## Important safety

Only install WinUSB with Zadig on this exact device/interface:

```text
Jumper T16 Serial Port (Interface 1)
USB ID: 0483 5740 01
```

Do not select hubs, keyboard, mouse, DFU bootloader, or other USB devices.
