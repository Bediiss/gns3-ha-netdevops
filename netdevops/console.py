"""Day-0 zero-touch bootstrap through the GNS3 telnet consoles.

A freshly booted IOSv/IOSvL2 has no IP and no SSH, so the only way in is its
serial console, which GNS3 exposes as a telnet port. This module drives that
console like a human would: answers the setup dialog, enters enable mode and
types the bootstrap config line by line, waiting for the device after each one.
"""
from __future__ import annotations

import re
import socket
import time

from .model import secrets

IAC = 255
PROMPT = re.compile(rb"(\S+?)(\(config[^)]*\))?([>#])\s*$")
YESNO = re.compile(rb"\[yes/no\]:?\s*$", re.I)


class Console:
    def __init__(self, host: str, port: int, name: str, log=None):
        self.name = name
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(0.5)
        self.log = log
        self.buf = b""

    # ---- low level -------------------------------------------------------
    def _recv(self) -> bytes:
        try:
            data = self.sock.recv(65536)
        except (socket.timeout, TimeoutError):
            return b""
        if not data:
            raise ConnectionError(f"{self.name}: console closed")
        out, i = bytearray(), 0
        while i < len(data):                      # strip telnet negotiation
            if data[i] == IAC and i + 1 < len(data):
                i += 3 if data[i + 1] in (251, 252, 253, 254) else 2
                continue
            out.append(data[i])
            i += 1
        if self.log:
            self.log.write(bytes(out).decode(errors="replace"))
        return bytes(out)

    def send(self, line: str) -> None:
        self.buf = b""
        self.sock.sendall(line.encode() + b"\r")

    def wait(self, timeout: float, *patterns: re.Pattern) -> re.Match | None:
        """Read until one of the patterns matches the end of the output."""
        end = time.time() + timeout
        while time.time() < end:
            self.buf += self._recv()
            tail = self.buf[-300:].rstrip(b"\x00")
            # IOS prints syslog lines asynchronously; only the last line matters
            last = tail.split(b"\n")[-1].replace(b"\r", b"")
            for p in patterns:
                m = p.search(last)
                if m:
                    return m
        return None

    # ---- high level ------------------------------------------------------
    def reach_exec(self, timeout: float = 300) -> bytes:
        """Get to a '>' or '#' prompt, whatever state the console is in."""
        enable_pw = secrets()["NET_ENABLE"]
        end = time.time() + timeout
        while time.time() < end:
            self.send("")
            m = self.wait(8, PROMPT, YESNO, re.compile(rb"Password:\s*$"), re.compile(rb"RETURN"))
            if not m:
                continue
            text = m.group(0)
            if YESNO.search(text):
                self.send("no")                   # initial configuration dialog
                time.sleep(2)
            elif text.strip().endswith(b"Password:"):
                self.send(enable_pw)
            elif m.re is PROMPT:
                if m.group(2):                    # stuck in config mode
                    self.send("end")
                    continue
                if m.group(3) == b">":
                    self.send("enable")
                    m2 = self.wait(10, PROMPT, re.compile(rb"Password:\s*$"))
                    if m2 and m2.group(0).strip().endswith(b"Password:"):
                        self.send(enable_pw)
                    continue
                return m.group(1)                 # privileged mode reached
        raise TimeoutError(f"{self.name}: no prompt on console after {timeout}s")

    def run_lines(self, lines: list[str], per_line_timeout: float = 90) -> None:
        for line in lines:
            self.send(line)
            m = self.wait(per_line_timeout, PROMPT, YESNO)
            if m is None:                         # a syslog line may have hidden the prompt
                self.send("")
                m = self.wait(15, PROMPT, YESNO)
            if m is None:
                raise TimeoutError(f"{self.name}: no prompt after '{line}'")
            if YESNO.search(m.group(0)):          # e.g. "replace existing RSA keys?"
                self.send("no")
                self.wait(per_line_timeout, PROMPT)
            if b"% Invalid input" in self.buf or b"% Incomplete" in self.buf:
                raise RuntimeError(f"{self.name}: device rejected '{line}'")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def bootstrap_lines(text: str) -> list[str]:
    skip = {"enable", "configure terminal", "end", "write memory"}
    return [ln.rstrip() for ln in text.splitlines()
            if ln.strip() and not ln.lstrip().startswith("!") and ln.strip() not in skip]


def bootstrap(name: str, host: str, port: int, text: str, log=None) -> str:
    con = Console(host, port, name, log)
    try:
        con.reach_exec()
        con.run_lines(["terminal length 0", "configure terminal"])
        con.run_lines(bootstrap_lines(text))
        con.run_lines(["end"])
        con.send("write memory")
        if not con.wait(120, re.compile(rb"#\s*$")) or b"[OK]" not in con.buf:
            # the [OK] can arrive just before the prompt; re-check the buffer
            if b"[OK]" not in con.buf:
                raise RuntimeError(f"{name}: write memory did not confirm [OK]")
        return "configured and saved"
    finally:
        con.close()
