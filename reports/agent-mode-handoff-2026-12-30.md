# Agent mode for the RC chain: handoff (2026-12-30)

Written for the next agent continuing this work. Read this file first, then
[jumper-t16-elrs-betaflight-handoff.md](jumper-t16-elrs-betaflight-handoff.md) for the hardware history.

## 1. Goal (the owner's words, summarised)

"Vibe-code the RC": plug the radio, the ExpressLRS module and the flight controller into the PC,
and an AI agent sees and changes everything itself. That means no reading values off the radio screen
and no switching USB modes by hand. It must work for Betaflight now and for iNAV or ArduPilot later.

Why the agent was blind before:
- EdgeTX USB is one mode at a time. **Storage** shows all settings (YAML on the SD card) but the
  radio stops transmitting (`edgeTxClose()` → `pulsesStop()`, verified in source). **Serial** keeps the
  radio running, but its CLI is a debug tool with no model, settings or ExpressLRS access. **Joystick**
  gives sticks only.
- ExpressLRS settings (Model Match etc.) live in the TX module and the receiver. On the radio they are
  reachable only through the ExpressLRS Lua menu on screen.
- No EdgeTX or ExpressLRS MCP server or skill exists (searched 2026-12-30). Community Betaflight MCP servers
  exist (jir13/mcp, nikfrants/mcp-betaflight, bvandevliet/betaflight-mcp; the last one needs BF 2025.12+).

Decision taken with the owner: a **custom EdgeTX firmware "agent mode"** instead of a Lua bridge.
The PC never mounts the SD card; it sends requests and the radio does the file work itself, so there is
no SD corruption and the radio keeps transmitting.

## 2. Current state

| Part | State |
| --- | --- |
| Build toolchain | **Done.** `C:\Users\eu300\tools\edgetx-build\`: ARM GCC 14.2.rel1 (the version EdgeTX CI uses), CMake 3.31.6, Ninja 1.12.1, Python venv `pyenv` with jinja2, pillow, lz4, pydantic, clang/libclang. Host compiler: MSYS2 ucrt64 gcc 14.2. MSYS2 pacman was **not** used: its database is in a partial-upgrade state and installing would have upgraded MSYS2 Python 3.12 (used by other tools). |
| Build script | **Done.** [firmware/build_t16.sh](../firmware/build_t16.sh) `<edgetx src> <build dir> [cmake opts]`. Same options as the official `t16` release (`-DPCB=X10 -DPCBREV=T16 -DINTERNAL_MODULE_MULTI=ON`). Windows fixes it contains: host compiler via `CC/CXX` env (passing `-DCMAKE_C_COMPILER` wipes the ARM sub-build cache and silently builds X9D+), `VIRTUAL_ENV` + `Python3_EXECUTABLE`, libclang DLL on `PATH`, and `EDGETX_CLANG_EXTRA_ARGS` consumed by `pyenv\Lib\site-packages\sitecustomize.py` (copy in [firmware/edgetx-agent-mode/sitecustomize.py](../firmware/edgetx-agent-mode/sitecustomize.py)), so libclang parses with `--target=arm-none-eabi` and the ARM toolchain headers. |
| Stock 2.12.2 build | **Done, verified.** `C:\Users\eu300\Documents\GitHub\edgetx-agent\build-t16-stock\arm-none-eabi\firmware.bin`, 1,594,592 bytes, string `edgetx-t16-pre-2.12.2-selfbuild (3673c518)`. Official `t16-3673c51.bin` is 1,594,400 bytes, same commit. This proves the toolchain. |
| EdgeTX source | `C:\Users\eu300\Documents\GitHub\edgetx-agent\` = shallow clone of tag **v2.12.2** (the version on the radio), local branch `agent-mode`. Not pushed anywhere. The full patch is exported to [firmware/edgetx-agent-mode/agent-mode.patch](../firmware/edgetx-agent-mode/agent-mode.patch). |
| Agent firmware | **Code written, compiles; final link fails** (see section 4). Not flashed. The radio still runs stock 2.12.2. |
| PC package `rcagent` | **Partly written, not run against hardware.** Done: `transport.py`, `radio.py`, `elrs.py`, `fc/base.py`, `fc/msp.py`, `fc/ardupilot.py`, `fc/__init__.py`. Missing: `chain.py`, `mcp_server.py`, `cli.py`, tests with a fake radio, `.mcp.json`, skill file. Python venv: `.venv\rcagent` (py 3.13: pyusb, libusb-package, pyserial, mcp, pymavlink, pytest). |
| Radio / ELRS / FC hardware | **Untouched today.** Nothing was written to any device. |

## 3. Firmware agent mode (EdgeTX 2.12.2 patch)

Build option `-DAGENT=ON` (needs CLI, which `t16` has). Stock behaviour is unchanged when the option is off.
Files:
- `radio/src/agent/agent.h`, `radio/src/agent/agent.cpp`: new module.
- `cli.cpp`: `ag` command. With AGENT, the line buffer is 1024 and the RX buffer 2048. After `hello`
  there is no echo, no prompt and no "repeat last command" on an empty line (that stock behaviour is
  dangerous for a machine), plus an overflow error for over-long lines.
- `main.cpp`: `agentPerMain()` in `perMain()`. Model load, screenshot and CRSF push run in the UI task.
- `keys.cpp`: `keys_input |= agentVirtualKeys()`. `gui/colorlcd/LvglWrapper.cpp`: `newPos += agentRotaryOffset()`.
- `targets/common/arm/CMakeLists.txt`: option AGENT. `bootloader/CMakeLists.txt`: `remove_definitions(-DAGENT)`.

Protocol over the existing USB serial (VCP mode CLI, already set in `RADIO/radio.yml`; WinUSB on
interface 1, endpoints 0x01/0x81):

```
request : ag <id> <verb> [args]        (single spaces, %XX escapes in paths)
response: @<id> = {json}  |  @<id> b <base64>  |  @<id> .ok [{json}]  |  @<id> .err <code> [text]
```

Verbs: `hello` (protocol/firmware info, switches the session to quiet mode), `echo on|off`, `info`
(active model file and name, receiver numbers, module types, CRSF module name and version, battery,
telemetry, RSSI, throttle %, guard, whether the UI is on the main view), `values` (sticks, pots, switches,
trims, 32 channel outputs, logical switches), `sensors`, `models`, `guard`, `ls`, `stat` (size + CRC32),
`get <path> <off> <len>` (base64, ≤4096), `put <name> <off> <b64>` (only into `/AGENT/TMP`),
`commit <name> <dest> <crc32> [force]`, `rm` (only under `/AGENT`), `mkdir`, `select <model.yml> [force]`,
`reload`, `save`, `screen` (PNG at `/AGENT/screen.png`), `key <menu|exit|enter|pgup|pgdn|up|down|left|right|plus|minus|model|tele|sys|shift|bind> [ms]`,
`rot <steps>`, `crsf <hex: type+payload>` (same framing as Lua `crossfireTelemetryPush`),
`crsfrx [max]` (frames from a queue registered with `registerTelemetryQueue`, so it does not compete with Lua).

Safety built in:
- Changes (commit, select, reload, key, rot, CRSF param write/command) are refused unless the throttle
  stick is below −50 %. The threshold is −50, not −95, because this radio's throttle low reads about −75 %
  (calibration history).
- `commit` first runs `storageCheck(true)`, moves the old file to `/AGENT/BACKUP/<date>-<time>_<path>`, then
  moves the new one in. If it is the active model it reloads it, and on a load failure it restores the backup
  and reloads that.
- `select` refuses while telemetry streams unless `force` is passed. It uses the same sequence as the
  model-select page.
- The ExpressLRS status poll (0x2D to field 0) is allowed without the guard (read-only).
- USB output waits on `usbSerialFreeSpace()` (the CDC TX ring overwrites itself when full).
- `radio.yml` commits return `reboot_required` (radio settings are not hot-reloaded; reboot right after,
  or a later save from RAM would overwrite the file).

## 4. What still has to be built (in order)

1. **Fix the link error, then build.**
   `undefined reference to stbi_write_png_to_func` (agent.cpp `opScreen`). The stb implementation lives in
   `radio/src/gui/screenshot.cpp`. Check whether it is compiled with `STB_IMAGE_WRITE_STATIC` / `STBIWDEF static`,
   or which `#if` branch is used for colour LCD. The simplest fix is to add an exported
   `const char* writeScreenshotToFile(const char* path)` to `screenshot.cpp` (reuse its snapshot + PNG code)
   and call it from `opScreen()`. Two `-Wformat-truncation` warnings in agent.cpp (lines ~70 and ~589) are harmless.
   Build: `cd C:\Users\eu300\Documents\GitHub\edgetx-agent` then
   `EDGETX_VERSION_SUFFIX=agent /c/Users/eu300/Documents/GitHub/jumper-t16-edgetx-usb-bridge/firmware/build_t16.sh /c/Users/eu300/Documents/GitHub/edgetx-agent build-t16-agent -DAGENT=ON`
   (Git Bash; about 10 min for a clean build). Output: `build-t16-agent\arm-none-eabi\firmware.bin`.
2. **Finish `rcagent`:** `chain.py` (radio `values.ch` −1024..1024 → expected µs `1500 + v/2`, compared with FC
   `MSP_RC` after `MSP_RX_MAP`; note MSP_RC is in function order roll, pitch, yaw, throttle, aux…).
   `mcp_server.py` (FastMCP): `rc_status`, radio_* (info, values, sensors, models, ls, read_file, write_file,
   select_model, reload, screenshot as an image, press, rotate, reboot), elrs_* (devices, params, set, status),
   fc_* (info, status, rc, cli with read-only default and backup before writes), `chain_check`. Write tools must
   also refuse when the FC reports armed. Then `cli.py`, tests with a fake radio transport, `.mcp.json` in this
   repo, and a skill `skills/rc-agent/SKILL.md` (workflow + safety rules).
3. **Flash and test on the bench** (needs the owner: props off, USB power only):
   - Recovery file ready: official `...\Technical-Archives\Jumper-T16-Maintenance\Downloads\EdgeTX_v2.12.2_Jumper_T16\firmware_zip_extracted\t16-3673c51.bin`.
   - Flash like in July (EdgeTX Buddy / DFU 0483:DF11, WinUSB already installed), or via the bootloader and
     the SD card `FIRMWARE` folder.
   - Test order: `hello` → `info` → `values` (move sticks) → `models` → `get /RADIO/radio.yml` →
     `screen` → ELRS `devices`/`status`/`params` → only then any write.
   - Optional one-time radio settings: USB mode default = Serial (`USBMode` in radio.yml) so there is no prompt at plug-in.
4. **Betaflight:** no update needed for the MCP (MSP v1 works on 4.3.2). Update later as its own step, with a
   `diff all` backup first, for the reworked GPS Rescue in 4.4+.

## 5. Fixing the actual drone problem (works today, without agent mode)

Symptom: ELRS Lua header `Model Mismatch 0/50 C`, Betaflight 100 % `RXLOSS`. With a model mismatch the
receiver is connected but sends no channels to the FC. Most likely cause: the radio is on **MODEL01**
(4 channels only, no AUX, so no ARM switch), while **ELRS DRONE** (`model26.yml`, SF/SB/SH/SD on CH5–CH8)
is the model that matches the FC (ARM on AUX1).

Bench steps (props off, drone on USB only):
1. On the radio, select the model **ELRS DRONE**. If the mismatch disappears, that was it.
2. If it still shows Model Mismatch: SYS → Tools → ExpressLRS. While `C` is shown, set **Model Match Off,
   then On**, so the receiver stores this model's receiver number. If only this drone is flown, Off is also OK.
3. Betaflight Configurator, Receiver tab: RXLOSS gone, bars follow the sticks. Check the order (AETR1234 in
   the December snapshot), the ARM switch on AUX1 (SF) with the arm switch low first, and the modes on AUX2–4.
4. If RXLOSS stays after the match is fixed: receiver power, CRSF on UART2, TX/RX wires crossed, solder joints.
   Do not flash anything to diagnose wiring.

## 6. Where everything is

| What | Where |
| --- | --- |
| This handoff, earlier handoff | `reports\` in this repo |
| Firmware patch (all EdgeTX changes) | `firmware\edgetx-agent-mode\agent-mode.patch` (apply on tag v2.12.2) |
| EdgeTX working copy, builds, logs | `C:\Users\eu300\Documents\GitHub\edgetx-agent\` (branch `agent-mode`, local commit) |
| Toolchain | `C:\Users\eu300\tools\edgetx-build\` |
| PC package | `rcagent\` in this repo, venv `.venv\rcagent` |
| USB facts | `docs\jumper_t16_edgetx_usb_bridge.md` (WinUSB on MI_01, Windows COM is broken) |
