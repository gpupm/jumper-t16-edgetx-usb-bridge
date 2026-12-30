"""Client for the EdgeTX agent-mode protocol (see firmware/edgetx-agent-mode).

Request : ag <id> <verb> [args...]\\n
Response: @<id> = {json} | @<id> b <base64> | @<id> .ok [{json}] | @<id> .err <code> [text]
"""

from __future__ import annotations

import base64
import json
import time
import urllib.parse
import zlib
from dataclasses import dataclass, field
from typing import Any, Optional

from .transport import Transport

MAX_LINE = 1024          # firmware CLI line buffer in agent mode
PUT_CHUNK = 600          # raw bytes per put line (800 base64 chars)
GET_CHUNK = 4096         # firmware maximum per get


class AgentError(RuntimeError):
    def __init__(self, code: str, text: str = ""):
        super().__init__(f"{code} {text}".strip())
        self.code = code
        self.text = text


class NotAgentFirmware(RuntimeError):
    pass


@dataclass
class Reply:
    objects: list[dict] = field(default_factory=list)
    binary: bytes = b""
    result: dict = field(default_factory=dict)

    def merged(self) -> dict:
        out: dict = {}
        for obj in self.objects:
            out.update(obj)
        out.update(self.result)
        return out


def quote_path(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    return urllib.parse.quote(path, safe="/._-")


class Radio:
    def __init__(self, transport: Transport):
        self.t = transport
        self._buf = b""
        self._seq = 0
        self.hello_info: dict = {}

    # ---------------------------------------------------------------- core
    def _readline(self, deadline: float) -> Optional[str]:
        while b"\n" not in self._buf:
            left = deadline - time.time()
            if left <= 0:
                return None
            self._buf += self.t.read(min(left, 0.2))
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode("utf-8", errors="replace").strip("\r").lstrip("> ")

    def drain(self, quiet: float = 0.2) -> None:
        """Discard anything pending (echo, prompts, stale output)."""
        end = time.time() + quiet
        while time.time() < end:
            if self.t.read(0.05):
                end = time.time() + quiet
        self._buf = b""

    def request(self, verb: str, *args: Any, timeout: float = 5.0) -> Reply:
        self._seq = (self._seq + 1) % 100000
        rid = f"r{self._seq}"
        line = " ".join(["ag", rid, verb, *[str(a) for a in args]])
        data = (line + "\n").encode("ascii")
        if len(data) > MAX_LINE:
            raise ValueError(f"request line too long ({len(data)} bytes)")
        self.t.write(data)

        reply = Reply()
        chunks: list[bytes] = []
        prefix = f"@{rid} "
        deadline = time.time() + timeout
        while True:
            text = self._readline(deadline)
            if text is None:
                raise TimeoutError(f"radio did not answer '{verb}' within {timeout:.0f}s")
            if text.startswith("@? .err"):
                parts = text[8:].split(" ", 1)
                raise AgentError(parts[0], parts[1] if len(parts) > 1 else "")
            if not text.startswith(prefix):
                if text.startswith("Invalid command \"ag\""):
                    raise NotAgentFirmware("the radio runs stock EdgeTX: flash the agent-mode firmware first")
                continue  # echo, prompt, traces
            body = text[len(prefix):]
            if body.startswith("= "):
                reply.objects.append(json.loads(body[2:]))
            elif body.startswith("b "):
                chunks.append(base64.b64decode(body[2:]))
            elif body.startswith(".ok"):
                rest = body[3:].strip()
                reply.result = json.loads(rest) if rest else {}
                reply.binary = b"".join(chunks)
                return reply
            elif body.startswith(".err"):
                parts = body[5:].split(" ", 1)
                raise AgentError(parts[0], parts[1] if len(parts) > 1 else "")

    def raw(self, line: str) -> None:
        """Send a plain CLI line (no agent framing), e.g. 'reboot'."""
        self.t.write((line + "\n").encode("ascii"))

    # ------------------------------------------------------------ session
    def hello(self) -> dict:
        self.drain()
        self.hello_info = self.request("hello", timeout=3).merged()
        self.drain(0.1)  # the stock CLI prints one prompt after hello
        return self.hello_info

    def info(self) -> dict:
        return self.request("info").merged()

    def values(self) -> dict:
        return self.request("values").merged()

    def sensors(self) -> list[dict]:
        return self.request("sensors").objects

    def models(self) -> list[dict]:
        return self.request("models").objects

    def guard(self) -> dict:
        return self.request("guard").merged()

    # -------------------------------------------------------------- files
    def ls(self, path: str) -> list[dict]:
        return self.request("ls", quote_path(path)).objects

    def stat(self, path: str) -> dict:
        return self.request("stat", quote_path(path), timeout=20).result

    def read_file(self, path: str) -> bytes:
        out = bytearray()
        offset = 0
        while True:
            r = self.request("get", quote_path(path), offset, GET_CHUNK, timeout=20)
            if f"{zlib.crc32(r.binary):08x}" != r.result.get("crc"):
                raise AgentError("crc_mismatch", f"{path} at {offset}")
            out += r.binary
            offset += len(r.binary)
            if r.result.get("eof") or not r.binary:
                return bytes(out)

    def write_file(self, path: str, data: bytes, force: bool = False) -> dict:
        """Upload to /AGENT/TMP, then commit: the radio backs up the old file and moves the new one in.

        Committing the active model reloads it on the radio; a failed load is rolled back.
        """
        crc = f"{zlib.crc32(data):08x}"
        name = f"up_{crc}.tmp"
        offset = 0
        if not data:
            self.request("put", name, 0, "")
        while offset < len(data):
            chunk = data[offset : offset + PUT_CHUNK]
            self.request("put", name, offset, base64.b64encode(chunk).decode("ascii"), timeout=10)
            offset += len(chunk)
        args = [name, quote_path(path), crc] + (["force"] if force else [])
        return self.request("commit", *args, timeout=25).result

    def remove_agent_file(self, path: str) -> None:
        self.request("rm", quote_path(path))

    # ------------------------------------------------------------- models
    def select_model(self, filename: str, force: bool = False) -> dict:
        return self.request("select", filename, *(["force"] if force else []), timeout=25).result

    def reload_model(self, force: bool = False) -> dict:
        return self.request("reload", *(["force"] if force else []), timeout=25).result

    def save(self) -> None:
        self.request("save", timeout=20)

    # ------------------------------------------------------------- screen
    def screenshot(self) -> bytes:
        r = self.request("screen", timeout=15)
        return self.read_file(r.result.get("path", "/AGENT/screen.png"))

    def press(self, key: str, ms: int = 120) -> None:
        self.request("key", key, int(ms), timeout=ms / 1000 + 3)

    def rotate(self, steps: int) -> None:
        self.request("rot", int(steps))

    # --------------------------------------------------------------- CRSF
    def crsf_send(self, frame_type: int, payload: bytes) -> None:
        hexstr = bytes([frame_type]).hex() + payload.hex()
        self.request("crsf", hexstr, timeout=25)

    def crsf_receive(self, max_frames: int = 16) -> list[bytes]:
        """Frames from the module as [type, payload...] (address, length and CRC stripped)."""
        return [bytes.fromhex(o["f"]) for o in self.request("crsfrx", max_frames).objects]

    def reboot(self) -> None:
        self.raw("reboot")
