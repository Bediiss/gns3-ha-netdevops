"""Chaos / failover test: kill a node through the GNS3 API while traffic flows,
and measure how long the network was down.

Traffic source: the probe SVI on ASW1 (VLAN 10) pinging 8.8.8.8 on the ISP.
Path in steady state: ASW1 -> CSW1 (HSRP active) -> FW1 -> R1 (NAT) -> ISP.
Every lost echo costs ~1 s (timeout 1), so lost pings ~= outage in seconds.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime

from .devices import connect
from .gns3 import GNS3
from .model import ROOT, load_hosts

RESULTS = ROOT / "results"

SCENARIOS = {
    "r1": "Edge router R1 fails (primary internet exit)",
    "fw1": "Firewall FW1 fails (active firewall)",
    "csw1": "Core switch CSW1 fails (HSRP active for USERS)",
    "r2": "Edge router R2 fails (standby - expect ~0 loss)",
    "fw2": "Firewall FW2 fails (standby - expect ~0 loss)",
}


def _ping_from_probe(count: int, result: dict, target: str = "8.8.8.8") -> None:
    hosts = load_hosts()
    vlan = hosts["asw1"]["probe"]["vlan"]
    with connect("asw1", hosts) as conn:
        conn.enable()
        result["start"] = time.time()
        result["raw"] = conn.send_command(
            f"ping {target} source Vlan{vlan} repeat {count} timeout 1",
            read_timeout=count * 2 + 120,
        )
        result["end"] = time.time()


def _parse(raw: str) -> dict:
    marks = "".join(ln.strip() for ln in raw.splitlines() if re.fullmatch(r"[!.U]+", ln.strip()))
    m = re.search(r"Success rate is (\d+) percent \((\d+)/(\d+)\)", raw)
    lost = marks.count(".") + marks.count("U")
    # longest consecutive run of losses = the actual outage window
    longest = max((len(x) for x in re.findall(r"[.U]+", marks)), default=0)
    return {
        "sent": int(m.group(3)) if m else len(marks),
        "received": int(m.group(2)) if m else marks.count("!"),
        "success_pct": int(m.group(1)) if m else None,
        "lost": lost,
        "outage_s_estimate": longest,  # 1 lost echo ~= 1 s with timeout 1
    }


def run(node: str, count: int = 1500, warmup: float = 8.0, restart: bool = True) -> dict:
    gns3 = GNS3()
    print(f"[failover] scenario: {SCENARIOS.get(node, node)}")
    result: dict = {}
    t = threading.Thread(target=_ping_from_probe, args=(count, result), daemon=True)
    t.start()
    time.sleep(warmup)
    print(f"[failover] stopping node {node} via GNS3 API ({gns3.api})")
    t_fail = time.time()
    gns3.stop(node)
    t.join()
    stats = _parse(result.get("raw", ""))
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "node": node,
        "scenario": SCENARIOS.get(node, node),
        "failure_at_s": round(t_fail - result.get("start", t_fail), 1),
        **stats,
    }
    print(f"[failover] {json.dumps(record, indent=2)}")
    if restart:
        print(f"[failover] restarting {node}")
        gns3.start(node)
    _save(record)
    return record


def _save(record: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    jl = RESULTS / "failover.jsonl"
    with jl.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    md = RESULTS / "failover.md"
    if not md.exists():
        md.write_text(
            "| Date | Failed node | Scenario | Sent | Lost | Outage (~s) |\n"
            "|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    with md.open("a", encoding="utf-8") as f:
        f.write(
            f"| {record['timestamp']} | {record['node'].upper()} | {record['scenario']} | "
            f"{record['sent']} | {record['lost']} | {record['outage_s_estimate']} |\n"
        )
