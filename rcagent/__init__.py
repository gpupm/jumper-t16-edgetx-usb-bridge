"""rcagent: let an AI agent see and drive an RC setup (EdgeTX radio, ExpressLRS, flight controller).

Layers:
  transport.py   USB link to the radio (WinUSB, or a COM port where Windows' driver works)
  radio.py       client for the EdgeTX agent-mode protocol (firmware patch in firmware/)
  elrs.py        ExpressLRS/CRSF parameter protocol, tunnelled through the radio
  fc/            flight controllers: Betaflight + iNAV (MSP), ArduPilot (MAVLink)
  chain.py       end-to-end check: radio channel outputs vs. what the flight controller receives
  mcp_server.py  MCP server exposing all of it as tools
"""

__version__ = "0.1.0"
