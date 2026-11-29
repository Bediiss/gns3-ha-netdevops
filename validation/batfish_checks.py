"""Pre-deployment validation with Batfish (runs in CI, no lab needed).

Batfish builds a model of the network from the rendered configs and answers
questions about it. Most importantly we *simulate failures* (deactivate R1,
FW1, CSW1, and a double failure) and prove users can still reach the internet
before any config is pushed to a device.

Usage:  python validation/batfish_checks.py [--host localhost]
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pybatfish.client.session import Session  # noqa: E402
from pybatfish.datamodel.flow import HeaderConstraints  # noqa: E402

from netdevops.render import render_all  # noqa: E402

SUCCESS = {"ACCEPTED", "DELIVERED_TO_SUBNET", "EXITS_NETWORK"}
INTERNET = "8.8.8.8"
results: list[tuple[str, bool, str, bool]] = []   # (name, passed, detail, hard)


def check(name: str, passed: bool, detail: str = "", hard: bool = True) -> None:
    results.append((name, passed, detail, hard))
    tag = "PASS" if passed else ("FAIL" if hard else "WARN")
    print(f"[{tag}] {name}" + (f" - {detail}" if detail else ""))


def connect(host: str) -> Session:
    for attempt in range(30):
        try:
            bf = Session(host=host)
            bf.set_network("gns3-ha-netdevops")
            return bf
        except Exception:  # noqa: BLE001 - batfish container still booting
            print(f"waiting for Batfish on {host} ({attempt + 1}/30)...")
            time.sleep(5)
    sys.exit("Batfish is not reachable")


def trace(bf: Session, start: str, src: str, dst: str, snapshot: str, port: int = 443):
    hc = HeaderConstraints(srcIps=src, dstIps=dst, ipProtocols=["TCP"], dstPorts=str(port))
    frame = bf.q.traceroute(startLocation=start, headers=hc).answer(snapshot=snapshot).frame()
    traces = frame.iloc[0]["Traces"]
    dispositions = {t.disposition for t in traces}
    paths = [[h.node for h in t.hops] for t in traces]
    return dispositions, paths


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("BATFISH_HOST", "localhost"))
    args = ap.parse_args()

    # 1. Build a Batfish snapshot from freshly rendered configs
    snap = Path(tempfile.mkdtemp()) / "snapshot"
    render_all(snap / "configs")
    shutil.rmtree(snap / "configs" / "bootstrap")
    bf = connect(args.host)
    bf.init_snapshot(str(snap), name="base", overwrite=True)

    # 2. Config hygiene
    parse = bf.q.fileParseStatus().answer().frame()
    failed = parse[parse["Status"] == "FAILED"]
    check("All configs parse", failed.empty, ", ".join(failed["File_Name"]))
    partial = parse[parse["Status"] != "PASSED"]
    check("No unrecognised config lines", partial.empty, ", ".join(partial["File_Name"]), hard=False)

    undef = bf.q.undefinedReferences().answer().frame()
    check("No undefined references (ACLs, route-maps...)", undef.empty,
          "; ".join(f"{r.File_Name}:{r.Ref_Name}" for r in undef.itertuples()))

    # 3. Control plane
    ospf = bf.q.ospfSessionCompatibility().answer().frame()
    bad = ospf[ospf["Session_Status"] != "ESTABLISHED"]
    check(f"OSPF adjacencies compatible ({len(ospf)} sessions)", bad.empty and len(ospf) > 0,
          "; ".join(f"{r.Interface}->{r.Remote_Interface}:{r.Session_Status}" for r in bad.itertuples()))

    bgp = bf.q.bgpSessionStatus().answer().frame()
    bad = bgp[bgp["Established_Status"] != "ESTABLISHED"]
    check(f"eBGP sessions to ISP establish ({len(bgp)} sessions)", bad.empty and len(bgp) >= 4,
          "; ".join(f"{r.Node}->{r.Remote_IP}:{r.Established_Status}" for r in bad.itertuples()))

    # 4. Steady state: users reach the internet through the PRIMARY path
    disp, paths = trace(bf, "@enter(csw1[Vlan10])", "10.10.10.50", INTERNET, "base")
    check("USERS -> Internet (steady state)", bool(disp & SUCCESS), f"{disp}")
    on_primary = all("fw1" in p and "r1" in p for p in paths)
    check("Steady-state path uses R1 + FW1 (deterministic, symmetric)", on_primary, str(paths[:1]))

    # 5. Failure simulation - the heart of a high-availability design
    scenarios = {
        "fail-r1": (["r1"], "csw1", {"r2"}),
        "fail-fw1": (["fw1"], "csw1", {"fw2"}),
        "fail-csw1": (["csw1"], "csw2", set()),
        "fail-r1-fw1": (["r1", "fw1"], "csw1", {"r2", "fw2"}),
        "fail-r2-fw2": (["r2", "fw2"], "csw2", {"r1", "fw1"}),
    }
    for name, (down, start_core, must_use) in scenarios.items():
        bf.fork_snapshot("base", name=name, deactivate_nodes=down, overwrite=True)
        disp, paths = trace(bf, f"@enter({start_core}[Vlan10])", "10.10.10.50", INTERNET, name)
        ok = bool(disp & SUCCESS) and all(must_use <= set(p) for p in paths)
        check(f"Survives failure of {'+'.join(d.upper() for d in down)}", ok, f"{disp} via {paths[:1]}")

    # 6. Link failure: both FW1 uplinks to the cores go down
    bf.fork_snapshot("base", name="fail-fw1-downlinks", overwrite=True, deactivate_interfaces=[
        _iface("fw1", "GigabitEthernet0/4"), _iface("fw1", "GigabitEthernet0/5")])
    disp, _ = trace(bf, "@enter(csw1[Vlan10])", "10.10.10.50", INTERNET, "fail-fw1-downlinks")
    check("Survives loss of both FW1 downlinks", bool(disp & SUCCESS), str(disp))

    # 7. Security policy
    disp, _ = trace(bf, "@enter(csw1[Vlan30])", "10.10.30.50", "10.10.20.10", "base", port=22)
    check("GUEST cannot reach SERVERS", not (disp & SUCCESS), str(disp))
    disp, _ = trace(bf, "@enter(csw2[Vlan30])", "10.10.30.50", INTERNET, "base")
    check("GUEST can reach the Internet", bool(disp & SUCCESS), str(disp))
    disp, _ = trace(bf, "@enter(r1[GigabitEthernet0/1])", INTERNET, "10.10.20.10", "base", port=22)
    check("Unsolicited Internet -> SERVERS is blocked (ZBF/NAT)", not (disp & SUCCESS), str(disp), hard=False)

    _summary()


def _iface(host: str, name: str):
    from pybatfish.datamodel.primitives import Interface
    return Interface(hostname=host, interface=name)


def _summary() -> None:
    hard_fail = [r for r in results if not r[1] and r[3]]
    lines = ["## Batfish pre-deployment validation", "", "| Check | Result |", "|---|---|"]
    for name, ok, detail, hard in results:
        icon = "✅" if ok else ("❌" if hard else "⚠️")
        lines.append(f"| {name} | {icon} {'' if ok else detail[:120]} |")
    summary = "\n".join(lines) + "\n"
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "batfish.md").write_text(summary, encoding="utf-8")
    print(f"\n{len(results) - len(hard_fail)}/{len(results)} checks passed")
    sys.exit(1 if hard_fail else 0)


if __name__ == "__main__":
    main()
