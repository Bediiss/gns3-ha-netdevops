#!/usr/bin/env python3
"""nd - NetDevOps CLI for the GNS3 high-availability lab.

  python nd.py render                 render configs/ + configs/bootstrap/ from inventory
  python nd.py bootstrap              day-0: name + mgmt IP + SSH via GNS3 consoles
  python nd.py docs                   regenerate docs/CABLING.md and docs/ADDRESSING.md
  python nd.py deploy [--hosts r1,r2] backup -> push -> verify -> commit | auto-rollback
  python nd.py verify                 run live state tests against the lab
  python nd.py rollback --hosts r1    restore last known-good (startup-config)
  python nd.py failover --node r1     chaos test: kill a node, measure the outage
  python nd.py ask "question"         read-only AI troubleshooting assistant
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time

from netdevops.model import ROOT, load_hosts


def _targets(arg: str | None) -> list[str]:
    hosts = list(load_hosts())
    if not arg:
        return hosts
    wanted = [h.strip().lower() for h in arg.split(",")]
    unknown = set(wanted) - set(hosts)
    if unknown:
        sys.exit(f"unknown host(s): {sorted(unknown)}")
    return wanted


def _report(results: dict, label: str) -> bool:
    ok = True
    for host, res in sorted(results.items()):
        if isinstance(res, Exception):
            ok = False
            print(f"  [FAIL] {host}: {label}: {res}")
        else:
            print(f"  [ OK ] {host}: {label}")
    return ok


def cmd_render(_):
    from netdevops.render import render_all

    for host, path in render_all().items():
        print(f"  rendered {host:5s} -> {path.relative_to(ROOT)}")


def cmd_bootstrap(args):
    """Day-0: configure name, mgmt IP and SSH over the GNS3 consoles, in parallel."""
    from netdevops import devices
    from netdevops.console import bootstrap
    from netdevops.gns3 import GNS3
    from netdevops.render import CONFIGS, render_all

    render_all()
    gns3 = GNS3()
    targets = _targets(args.hosts)
    (ROOT / "logs").mkdir(exist_ok=True)

    def one(h):
        host, port = gns3.console(h)
        text = (CONFIGS / "bootstrap" / f"{h}.txt").read_text(encoding="utf-8")
        with open(ROOT / "logs" / f"{h}-console.log", "w", encoding="utf-8") as log:
            return bootstrap(h, host, port, text, log)

    print(f"bootstrapping {len(targets)} devices over their consoles (GNS3 API {gns3.api})")
    _report(devices.run_parallel(one, targets, workers=8), "bootstrap")
    print("console transcripts in logs\\<host>-console.log")


def cmd_docs(_):
    from netdevops.docs import write_docs

    for p in write_docs():
        print(f"  wrote {p.relative_to(ROOT)}")


def _live_tests() -> bool:
    return subprocess.call([sys.executable, "-m", "pytest", "-q", "tests/live"], cwd=ROOT) == 0


def cmd_deploy(args):
    from netdevops import devices
    from netdevops.render import CONFIGS, render_all

    targets = _targets(args.hosts)
    render_all()
    print("1/4 backup running-configs")
    if not _report(devices.run_parallel(devices.backup, targets), "backup"):
        sys.exit("aborting: could not back up every device")
    print("2/4 push rendered configs (running-config only)")
    pushed = devices.run_parallel(
        lambda h: devices.push(h, CONFIGS / f"{h}.cfg"), targets, workers=args.workers
    )
    push_ok = _report(pushed, "push")
    if push_ok:
        print(f"3/4 waiting {args.settle}s for protocols to converge, then live tests")
        time.sleep(args.settle)
    if push_ok and (args.skip_tests or _live_tests()):
        print("4/4 tests passed -> write memory (new known-good)")
        _report(devices.run_parallel(devices.commit, targets), "commit")
        return
    print("4/4 FAILED -> automatic rollback to startup-config (last known-good)")
    _report(devices.run_parallel(devices.rollback, targets, workers=args.workers), "rollback")
    print("session logs for every device are in logs\\<host>.log")
    sys.exit(1)


def cmd_verify(_):
    sys.exit(0 if _live_tests() else 1)


def cmd_rollback(args):
    from netdevops import devices

    _report(devices.run_parallel(devices.rollback, _targets(args.hosts)), "rollback")


def cmd_failover(args):
    from netdevops.failover import SCENARIOS, run

    nodes = list(SCENARIOS) if args.node == "all" else [args.node]
    for n in nodes:
        run(n, count=args.count, restart=not args.no_restart)
        if len(nodes) > 1:
            print(f"  waiting {args.recover}s for {n} to boot and the network to re-stabilise")
            time.sleep(args.recover)
    print("results appended to results/failover.md")


def cmd_ask(args):
    from netdevops.assistant import ask

    print("\n" + ask(" ".join(args.question)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("render").set_defaults(func=cmd_render)
    sub.add_parser("docs").set_defaults(func=cmd_docs)
    b = sub.add_parser("bootstrap")
    b.add_argument("--hosts")
    b.set_defaults(func=cmd_bootstrap)
    d = sub.add_parser("deploy")
    d.add_argument("--hosts")
    d.add_argument("--settle", type=int, default=45)
    d.add_argument("--skip-tests", action="store_true")
    d.add_argument("--workers", type=int, default=3, help="devices configured in parallel")
    d.set_defaults(func=cmd_deploy)
    sub.add_parser("verify").set_defaults(func=cmd_verify)
    r = sub.add_parser("rollback")
    r.add_argument("--hosts")
    r.set_defaults(func=cmd_rollback)
    f = sub.add_parser("failover")
    f.add_argument("--node", default="r1", help="r1|r2|fw1|fw2|csw1|all")
    f.add_argument("--count", type=int, default=1500)
    f.add_argument("--recover", type=int, default=180)
    f.add_argument("--no-restart", action="store_true")
    f.set_defaults(func=cmd_failover)
    a = sub.add_parser("ask")
    a.add_argument("question", nargs="+")
    a.set_defaults(func=cmd_ask)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
