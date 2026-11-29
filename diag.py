"""Collect troubleshooting output from every hop of the USERS -> Internet path.

    python diag.py            -> writes logs/diag.txt
"""
from netdevops.devices import run_parallel, show

CHECKS = {
    "asw1": ["show ip interface brief", "show ip default-gateway", "show arp",
             "ping 10.10.10.1 source Vlan10 repeat 3", "ping 10.10.10.2 source Vlan10 repeat 3",
             "show spanning-tree vlan 10 brief", "show interfaces trunk"],
    "csw1": ["show standby brief", "show ip route 0.0.0.0", "show ip route 10.10.10.0",
             "ping 8.8.8.8 source Vlan10 repeat 3", "ping 10.255.3.1 repeat 3",
             "show ip ospf neighbor", "show interfaces trunk", "show etherchannel summary"],
    "csw2": ["show standby brief", "show ip route 0.0.0.0", "show ip ospf neighbor"],
    "fw1": ["show ip route 0.0.0.0", "show ip route 10.10.10.0", "show zone security",
            "show zone-pair security", "show policy-map type inspect zone-pair sessions",
            "show ip ospf neighbor", "ping 8.8.8.8 repeat 3"],
    "r1": ["show ip route 0.0.0.0", "show ip route 10.10.10.0", "show ip nat translations",
           "show ip nat statistics", "show ip bgp summary", "ping 8.8.8.8 repeat 3",
           "show ip ospf database external"],
    "isp": ["show ip route", "show ip bgp summary"],
}


def collect(host):
    parts = []
    for cmd in CHECKS[host]:
        try:
            out = show(host, cmd, read_timeout=90)
        except Exception as exc:  # noqa: BLE001
            out = f"ERROR: {exc}"
        parts.append(f"===== {host.upper()} # {cmd}\n{out}\n")
    return "".join(parts)


if __name__ == "__main__":
    res = run_parallel(collect, list(CHECKS), workers=3)
    text = "".join(str(res[h]) for h in CHECKS)
    with open("logs/diag.txt", "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote logs/diag.txt ({len(text)} chars)")
