# Current Jumper T16 / SpeedyBee F405 V3 / ELRS setup state

Date: 2026-07-25

This records the working state reached during the RC controller + drone setup session.

## Hardware identified

- Radio: Jumper T16 Pro Hall
- Radio firmware: EdgeTX `2.12.2`, target `t16`
- External RF module seen in ELRS Lua: `BETAFPV 2.4 Micro`
- Flight controller: `SpeedyBeeF405V3`
- Betaflight target: `SPEEDYBEEF405V3 (SBF4)`
- Betaflight version: `4.3.2`
- FC USB port on this PC: `COM4`

Both the radio and SpeedyBee FC use ST USB VID/PID `0483:5740`, so scripts must not select only by VID/PID. The radio bridge must select the radio by product/serial:

- Product: `Jumper T16 Serial Port`
- Serial: `00000000001B`

## Backups / snapshots saved

Saved under `logs/betaflight/`:

- `SpeedyBeeF405V3_20260725_134502.txt` — first full backup before RC changes
- `rx_diagnosis_20260725_140453.txt` — RX/serial diagnosis while RXLOSS was present
- `telemetry_lq_before_20260725_145421.txt` — telemetry/OSD state before display-related changes
- `long_range_comm_check_20260725_150032.txt` — final communication/safety check snapshot

## Radio changes made

A new EdgeTX model was created on the radio SD card:

- File: `MODELS/model26.yml`
- Name: `ELRS DRONE`
- External module: `TYPE_CROSSFIRE`
- Channels: 1–16
- Model registration ID changed from the copied `MODEL01` value to `ELRSDRN`
- `modelCustomScriptsDisabled` set to `OFF`
- ExpressLRS Lua script installed on radio SD card:
  - `SCRIPTS/TOOLS/elrs.lua`

The ExpressLRS Lua tool opened successfully and showed the BETAFPV module.

## Betaflight receiver/link configuration

Verified final FC receiver state:

```text
feature RX_SERIAL enabled
feature TELEMETRY enabled
serialrx_provider = CRSF
RX rate = 99–100Hz
RXLOSS = gone
```

The actual RC channel order from the radio was measured as:

```text
CH1 = Aileron
CH2 = Throttle
CH3 = Rudder
CH4 = Elevator
```

Betaflight map was changed to:

```text
map ATRE1234
```

Throttle/range settings were repaired after corrupted values were found:

```text
min_check = 1050
max_check = 1900
mid_rc = 1500
rx_min_usec = 988
rx_max_usec = 2012
rxrange 1 1240 2012
rxrange 3 1240 2012
```

Note: `rxrange 1` and `rxrange 3` were set because the live readings showed low throttle around `1240–1250` on the raw/mapped channel path. This cleared the Betaflight `THROTTLE` arming block during CLI status verification.

## Modes configured in Betaflight

Current configured mode ranges:

```text
AUX1 / CH5 high = ARM
AUX2 / CH6 low/mid = ANGLE/HORIZON, high = ACRO
AUX3 / CH7 high = BEEPER
AUX4 / CH8 high = GPS RESCUE
```

Exact CLI mode rows:

```text
aux 0 0 0 1800 2100 0 0
aux 1 1 1 900 1200 0 0
aux 2 2 1 1300 1700 0 0
aux 3 6 2 1800 2100 0 0
aux 4 46 3 1800 2100 0 0
```

## GPS / failsafe configuration

GPS and telemetry were left enabled.

Failsafe is configured for GPS Rescue:

```text
failsafe_procedure = GPS-RESCUE
gps_rescue_allow_arming_without_fix = ON
```

This means the craft can arm/take off before GPS has a fix. Tradeoff: GPS Rescue cannot work until GPS gets a valid fix and enough satellites.

Telemetry fields for GPS data are enabled:

```text
telemetry_disabled_lat_long = OFF
telemetry_disabled_ground_speed = OFF
telemetry_disabled_distance = OFF
telemetry_disabled_altitude = OFF
telemetry_disabled_heading = OFF
```

To store GPS coordinates on the radio, EdgeTX still needs telemetry sensors discovered while the receiver is linked and GPS is outputting data.

## OSD note

OSD layout should be changed manually by the user. Display-related changes made during troubleshooting were reverted to the previous values. This repo records communication setup, not an OSD design.

## Long-range ELRS settings still to set in Lua

These settings live in the ELRS TX module and should be set from the radio's ExpressLRS Lua tool:

```text
Packet Rate: 50Hz for maximum 2.4GHz range margin
Telem Ratio: Std or 1:16 for 50Hz
TX Power Max: highest stable/supported value for the BETAFPV module
Dynamic Power: Dyn
Model Match: Off unless intentionally using receiver IDs
```

Official ExpressLRS behavior used for interpretation:

- `C` in the Lua header means the TX module is connected to a receiver.
- The packet counter format shows bad/good packets between radio and TX module, e.g. `0/100` means 0 bad and 100 good packets.
- Dynamic Power requires telemetry to be enabled; telemetry ratio must not be `Off` or `Race`.

## Current verified state

Last verified communication check:

```text
RX rate: 99–100Hz
RXLOSS: gone
CRSF: active
TELEMETRY: enabled
Arming disable flags while connected by CLI: CLI
```

`CLI` is expected while connected through Betaflight CLI. It should disappear when disconnected from CLI/MSP.

## Not flight-ready until these checks pass

Before any powered bench or flight test:

1. Remove all propellers.
2. Open Betaflight Configurator Receiver tab.
3. Verify all stick directions:
   - Roll right moves Roll right.
   - Pitch forward/back moves correctly.
   - Throttle low is near 1000 and high near 2000.
   - Yaw right moves right.
4. Verify ARM switch on AUX1:
   - Low/off is disarmed.
   - High/on is armed.
5. Verify mode switch ranges.
6. Verify failsafe behavior with props removed.
7. Verify GPS gets enough satellites before relying on GPS Rescue.
8. In EdgeTX telemetry page, discover sensors after GPS fix so the radio can retain last GPS coordinates.

Do not perform a flight based only on CLI configuration; complete bench validation first.
