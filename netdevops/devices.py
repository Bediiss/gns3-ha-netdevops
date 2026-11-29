"""SSH helpers (Netmiko) + parallel execution across the inventory."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from .model import ROOT, load_hosts, secrets

BACKUPS = ROOT / "backups"
LOGS = ROOT / "logs"


def connect(host: str, hosts: dict | None = None):
    from netmiko import ConnectHandler  # imported lazily so CI doesn't need SSH

    hosts = hosts or load_hosts()
    sec = secrets()
    LOGS.mkdir(exist_ok=True)
    return ConnectHandler(
        device_type="cisco_ios",
        host=hosts[host]["mgmt_ip"],
        username=sec["NET_USER"],
        password=sec["NET_PASS"],
        secret=sec["NET_ENABLE"],
        fast_cli=False,
        conn_timeout=30,
        session_log=str(LOGS / f"{host}.log"),
        session_log_file_mode="append",
    )


def run_parallel(func, targets: list[str], workers: int = 8) -> dict:
    """Run func(host) on many hosts in parallel, return {host: result|Exception}."""
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(func, t): t for t in targets}
        for fut in as_completed(futures):
            host = futures[fut]
            try:
                results[host] = fut.result()
            except Exception as exc:  # noqa: BLE001 - report every failure
                results[host] = exc
    return results


def config_lines(path: Path) -> list[str]:
    """Lines to push: drop comments, blanks and the final 'end'."""
    lines = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.strip().startswith("!") or ln.strip() == "end":
            continue
        lines.append(ln)
    return lines


def backup(host: str) -> Path:
    BACKUPS.mkdir(exist_ok=True)
    with connect(host) as conn:
        conn.enable()
        running = conn.send_command("show running-config", read_timeout=60)
    path = BACKUPS / f"{host}-{datetime.now():%Y%m%d-%H%M%S}.cfg"
    path.write_text(running, encoding="utf-8")
    return path


def push(host: str, cfg_path: Path) -> str:
    """Push to running-config only. startup-config stays = last known good."""
    with connect(host) as conn:
        conn.enable()
        # cmd_verify=True: wait for the device to echo each line before sending the
        # next one. Slower, but a CPU-starved IOSv never loses or garbles commands.
        out = conn.send_config_set(
            config_lines(cfg_path), cmd_verify=True, read_timeout=120, exit_config_mode=True
        )
    errors = [ln for ln in out.splitlines() if re.match(r"^\s*% (Invalid|Incomplete|Ambiguous)", ln)]
    if errors:
        raise RuntimeError(f"{host}: device rejected {len(errors)} line(s): {errors[:3]}")
    return out


def commit(host: str) -> str:
    with connect(host) as conn:
        conn.enable()
        return conn.save_config()


def rollback(host: str) -> str:
    """Restore the last known-good config (startup-config) atomically."""
    with connect(host) as conn:
        conn.enable()
        return conn.send_command(
            "configure replace nvram:startup-config force",
            expect_string=r"#\s*$",
            read_timeout=600,
        )


def show(host: str, command: str, read_timeout: int = 60) -> str:
    with connect(host) as conn:
        conn.enable()
        return conn.send_command(command, read_timeout=read_timeout)
