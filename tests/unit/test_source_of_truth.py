"""Pre-flight checks on the source of truth - run in CI on every push.

These catch design mistakes before anything touches a device.
"""
import ipaddress
from collections import Counter

import pytest

from netdevops.model import all_ips, find_interface, load_hosts, load_network, routed_links
from netdevops.render import render_bootstrap, render_host

HOSTS = load_hosts()
NET = load_network()


@pytest.mark.parametrize("host", list(HOSTS))
def test_every_host_renders(host):
    cfg = render_host(host)
    assert cfg.startswith("! =====")
    assert f"hostname {host.upper()}" in cfg
    assert cfg.rstrip().endswith("end")
    assert render_bootstrap(host)


@pytest.mark.parametrize("host,itf", routed_links(HOSTS), ids=lambda x: x if isinstance(x, str) else x["name"])
def test_links_are_symmetric_and_consistent(host, itf):
    peer_host, peer_if = itf["peer"].split(":")
    peer = find_interface(HOSTS, peer_host, peer_if)
    assert peer is not None, f"{host} {itf['name']}: peer {itf['peer']} does not exist"
    assert peer["peer"] == f"{host}:{itf['name']}", "peer does not point back"
    a, b = ipaddress.ip_interface(itf["ip"]), ipaddress.ip_interface(peer["ip"])
    assert a.network == b.network, f"{itf['ip']} and {peer['ip']} not in the same subnet"
    assert a.ip != b.ip
    assert ("ospf" in itf) == ("ospf" in peer), "OSPF enabled on one side only"
    if "ospf" in itf:
        assert itf["ospf"].get("fast_hello", False) == peer["ospf"].get("fast_hello", False), "OSPF timer mismatch"
    assert itf.get("bfd", False) == peer.get("bfd", False), "BFD enabled on one side only"


def test_no_duplicate_ip_addresses():
    ips = [str(ipaddress.ip_interface(ip).ip) for _, _, ip in all_ips(HOSTS, NET)]
    dups = [ip for ip, n in Counter(ips).items() if n > 1]
    assert not dups, f"duplicate IPs: {dups}"


def test_mgmt_addresses_in_mgmt_subnet():
    subnet = ipaddress.ip_network(NET["mgmt"]["subnet"])
    for name, h in HOSTS.items():
        assert ipaddress.ip_address(h["mgmt_ip"]) in subnet, name


def test_unique_router_ids():
    rids = [h["router_id"] for h in HOSTS.values() if "router_id" in h]
    assert len(rids) == len(set(rids))


def test_hsrp_design():
    cores = [n for n, h in HOSTS.items() if h["role"] == "core"]
    assert len(cores) == 2, "HA needs exactly two core switches"
    for v in NET["vlans"]:
        net = ipaddress.ip_network(v["subnet"])
        assert ipaddress.ip_address(v["vip"]) in net
        assert v["primary"] in cores


def test_dhcp_split_scopes_do_not_overlap():
    a, b = NET["dhcp_split"]["csw1"], NET["dhcp_split"]["csw2"]
    assert a[1] < b[0] or b[1] < a[0]


def test_every_tier_is_redundant():
    """The whole point of the project: no single device in any tier."""
    roles = Counter(h["role"] for h in HOSTS.values())
    for role in ("edge", "firewall", "core"):
        assert roles[role] >= 2, f"tier '{role}' is a single point of failure"


def test_dual_homing():
    """Each edge router reaches both firewalls; each firewall reaches both cores."""
    def peers(host, role):
        return {i["peer"].split(":")[0] for i in HOSTS[host]["interfaces"] if HOSTS[i["peer"].split(":")[0]]["role"] == role}

    for r in (n for n, h in HOSTS.items() if h["role"] == "edge"):
        assert len(peers(r, "firewall")) == 2, f"{r} not dual-homed to firewalls"
    for f in (n for n, h in HOSTS.items() if h["role"] == "firewall"):
        assert len(peers(f, "core")) == 2, f"{f} not dual-homed to cores"
        assert len(peers(f, "edge")) == 2, f"{f} not dual-homed to edge routers"


def test_primary_path_is_deterministic():
    """R1 must be preferred over R2, FW1 over FW2 (stateful firewall needs symmetry)."""
    assert HOSTS["r1"]["default_metric"] < HOSTS["r2"]["default_metric"]
    for core in ("csw1", "csw2"):
        cost = {i["peer"].split(":")[0]: i["ospf"]["cost"] for i in HOSTS[core]["interfaces"]}
        assert cost["fw1"] < cost["fw2"]


def test_no_hardcoded_secrets_in_templates():
    """Every secret in a template must come from the environment (sec.*)."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2]
    pattern = re.compile(r"\b(secret|password|key-string|community)\b\s+(\S+)", re.I)
    for p in (root / "templates").glob("*.j2"):
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            for m in pattern.finditer(line):
                assert m.group(2).startswith("{{"), f"{p.name}:{n} hard-coded secret"
    inv = (root / "inventory" / "hosts.yaml").read_text(encoding="utf-8").lower()
    assert "password" not in inv and "secret" not in inv
