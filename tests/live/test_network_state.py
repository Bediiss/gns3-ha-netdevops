"""Post-deployment tests against the running GNS3 lab (SSH).

Run with:  python nd.py verify     (or: pytest tests/live -v)
The expected state is derived from the same inventory used to build configs,
so the tests and the configs can never drift apart.
"""
import re

import pytest

from netdevops.devices import run_parallel, show
from netdevops.model import load_hosts, load_network

HOSTS = load_hosts()
NET = load_network()

OSPF_ROUTERS = [n for n, h in HOSTS.items() if h["role"] in ("edge", "firewall", "core")]
COMMANDS = {
    "ospf": "show ip ospf neighbor",
    "bgp": "show ip bgp summary",
    "hsrp": "show standby brief",
    "route": "show ip route 0.0.0.0",
    "po": "show etherchannel summary",
}


@pytest.fixture(scope="session")
def outputs():
    """Collect every command once, in parallel."""
    jobs = []
    for n in OSPF_ROUTERS:
        jobs.append((n, "ospf"))
        jobs.append((n, "route"))
    jobs += [(n, "bgp") for n, h in HOSTS.items() if "bgp" in h]
    jobs += [(n, k) for n, h in HOSTS.items() if h["role"] == "core" for k in ("hsrp", "po")]
    res = run_parallel(lambda j: show(j[0], COMMANDS[j[1]]), jobs, workers=10)
    for job, out in res.items():
        if isinstance(out, Exception):
            pytest.fail(f"{job[0]}: cannot run '{COMMANDS[job[1]]}': {out}")
    return res


def expected_ospf_neighbors(host: str) -> int:
    n = sum(1 for i in HOSTS[host].get("interfaces", []) if "ospf" in i)
    return n + (1 if HOSTS[host].get("core_transit") else 0)


@pytest.mark.parametrize("host", OSPF_ROUTERS)
def test_ospf_neighbors_full(outputs, host):
    full = len(re.findall(r"\bFULL/", outputs[(host, "ospf")]))
    assert full == expected_ospf_neighbors(host), outputs[(host, "ospf")]


@pytest.mark.parametrize("host", [n for n, h in HOSTS.items() if "bgp" in h])
def test_bgp_sessions_established(outputs, host):
    out = outputs[(host, "bgp")]
    for nb in HOSTS[host]["bgp"]["neighbors"]:
        line = next((ln for ln in out.splitlines() if ln.startswith(nb["ip"] + " ")), "")
        # last column is a prefix count when Established, a state name otherwise
        assert line and line.split()[-1].isdigit(), f"{host} -> {nb['ip']} not established:\n{out}"


@pytest.mark.parametrize("host", OSPF_ROUTERS)
def test_default_route_present(outputs, host):
    assert "% Network not in table" not in outputs[(host, "route")], f"{host} has no default route"


@pytest.mark.parametrize("vlan", NET["vlans"], ids=lambda v: f"vlan{v['id']}")
def test_hsrp_roles_match_design(outputs, vlan):
    for core in ("csw1", "csw2"):
        out = outputs[(core, "hsrp")]
        line = next((ln for ln in out.splitlines() if re.match(rf"^\s*Vl{vlan['id']}\s", ln)), "")
        want = "Active" if vlan["primary"] == core else "Standby"
        assert want in line, f"{core} VLAN{vlan['id']}: expected {want}\n{out}"


@pytest.mark.parametrize("core", ["csw1", "csw2"])
def test_port_channel_up(outputs, core):
    assert re.search(r"Po1\((SU|RU)\)", outputs[(core, "po")]), outputs[(core, "po")]


def test_end_to_end_users_to_internet():
    vlan = HOSTS["asw1"]["probe"]["vlan"]
    out = show("asw1", f"ping 8.8.8.8 source Vlan{vlan} repeat 20", read_timeout=90)
    m = re.search(r"Success rate is (\d+) percent", out)
    assert m and int(m.group(1)) >= 80, out


def test_steady_state_path_uses_primary_firewall():
    """The default route on each core must point to FW1 (cost 10), not FW2 (cost 100)."""
    fw1_ips = {i["ip"].split("/")[0] for i in HOSTS["fw1"]["interfaces"]}
    fw2_ips = {i["ip"].split("/")[0] for i in HOSTS["fw2"]["interfaces"]}
    for core in ("csw1", "csw2"):
        out = show(core, "show ip route 0.0.0.0")
        assert any(ip in out for ip in fw1_ips), f"{core}: default route not via FW1\n{out}"
        assert not any(ip in out for ip in fw2_ips), f"{core}: default route uses FW2\n{out}"
