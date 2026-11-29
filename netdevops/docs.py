"""Generate cabling + addressing documentation from the source of truth."""
from __future__ import annotations

from .model import ROOT, load_hosts, load_network, svi_ip

DOCS = ROOT / "docs"


def cabling_md() -> str:
    hosts = load_hosts()
    rows, seen = [], set()
    for name, h in hosts.items():
        for itf in h.get("interfaces", []):
            peer_host, peer_if = itf["peer"].split(":")
            key = tuple(sorted([(name, itf["name"]), (peer_host, peer_if)]))
            if key in seen:
                continue
            seen.add(key)
            rows.append(f"| {name.upper()} | {itf['name']} | {peer_host.upper()} | {peer_if} | {itf['ip']} | routed |")
        for pc in h.get("port_channels", []):
            for mem in pc["members"]:
                peer = "CSW2" if name == "csw1" else "CSW1"
                key = tuple(sorted([(name, mem), (peer.lower(), mem)]))
                if key not in seen:
                    seen.add(key)
                    rows.append(f"| {name.upper()} | {mem} | {peer} | {mem} | - | LACP Po{pc['id']} trunk |")
        if h["role"] == "core":
            for t in h.get("trunks", []):
                peer_if = "GigabitEthernet0/1" if name == "csw1" else "GigabitEthernet0/2"
                rows.append(f"| {name.upper()} | {t['name']} | ASW1 | {peer_if} | - | trunk |")
        for p in h.get("access_ports", []):
            v = next(x for x in load_network()["vlans"] if x["id"] == p["vlan"])
            addr = "DHCP" if v["dhcp"] else f"static {v['subnet'].rsplit('.', 1)[0]}.10/24 gw {v['vip']}"
            rows.append(f"| {name.upper()} | {p['name']} | {p['desc'].split(' ')[0]} (VPCS) | e0 | {addr} (VLAN {p['vlan']}) | access |")
    mgmt = [f"| {n.upper()} | GigabitEthernet0/0 | MGMT-SW | any | {h['mgmt_ip']}/24 | OOB mgmt |" for n, h in hosts.items()]
    header = "| Device | Interface | Peer | Peer interface | IP | Type |\n|---|---|---|---|---|---|\n"
    adapters = (
        "\n**GNS3 adapters:** set IOSv nodes R1, R2, FW1, FW2 to **6** network adapters "
        "(Gi0/0-Gi0/5); IOSvL2 has 16 by default.\n"
    )
    return "# Cabling plan (generated - `python nd.py docs`)\n\n" + header + "\n".join(rows + mgmt) + "\n" + adapters


def addressing_md() -> str:
    hosts, net = load_hosts(), load_network()
    out = ["# Addressing plan (generated - `python nd.py docs`)\n", "## VLANs\n",
           "| VLAN | Name | Subnet | HSRP VIP | CSW1 | CSW2 | Active | DHCP |", "|---|---|---|---|---|---|---|---|"]
    for v in net["vlans"]:
        out.append(
            f"| {v['id']} | {v['name']} | {v['subnet']} | {v['vip']} | {svi_ip(v, hosts['csw1']['svi_host'])} | "
            f"{svi_ip(v, hosts['csw2']['svi_host'])} | {v['primary'].upper()} | {'split-scope' if v['dhcp'] else 'static'} |"
        )
    out += ["\n## Devices\n", "| Device | Role | Mgmt IP | Router-ID |", "|---|---|---|---|"]
    for n, h in hosts.items():
        out.append(f"| {n.upper()} | {h['role']} | {h['mgmt_ip']} | {h.get('router_id', '-')} |")
    out += ["\n## BGP\n", f"ISP AS {net['asn']['isp']} <-> CORP AS {net['asn']['corp']} "
            "(ISP sends default only, CORP announces nothing; NAT overload on R1/R2).\n"]
    return "\n".join(out) + "\n"


def write_docs() -> list:
    DOCS.mkdir(exist_ok=True)
    files = [(DOCS / "CABLING.md", cabling_md()), (DOCS / "ADDRESSING.md", addressing_md())]
    for p, txt in files:
        p.write_text(txt, encoding="utf-8")
    return [p for p, _ in files]
