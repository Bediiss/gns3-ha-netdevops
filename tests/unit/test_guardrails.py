"""The AI assistant must stay read-only - these guardrails are tested in CI."""
import pytest

from netdevops.assistant import is_allowed, redact, topology_summary
from netdevops.failover import _parse
from netdevops.model import load_hosts

HOSTS = load_hosts()


@pytest.mark.parametrize("cmd", [
    "show ip ospf neighbor",
    "show standby brief",
    "show ip bgp summary",
    "show running-config | section router ospf",
    "ping 8.8.8.8 source Vlan10",
    "traceroute 8.8.8.8",
])
def test_read_only_commands_allowed(cmd):
    assert is_allowed("r1", cmd, HOSTS)


@pytest.mark.parametrize("cmd", [
    "configure terminal",
    "conf t",
    "reload",
    "write memory",
    "copy running-config startup-config",
    "clear ip ospf process",
    "debug all",
    "show run ; reload",
    "show version\nconfigure terminal",
    "delete flash:vios.bin",
])
def test_dangerous_commands_refused(cmd):
    assert not is_allowed("r1", cmd, HOSTS)


def test_unknown_device_refused():
    assert not is_allowed("google-core-router", "show version", HOSTS)


def test_secrets_are_redacted():
    out = redact("username netadmin privilege 15 secret 9 $9$abc\n standby 10 authentication md5 key-string hunter2\nsnmp-server community public RO")
    assert "hunter2" not in out and "public RO" not in out and "$9$abc" not in out


def test_topology_summary_mentions_every_device():
    s = topology_summary()
    assert all(h in s for h in HOSTS)


def test_failover_parser_measures_longest_outage():
    raw = "Sending 20, 100-byte ICMP Echos\n!!!!!!!!\n...!!!!!!!!!\nSuccess rate is 85 percent (17/20)"
    r = _parse(raw)
    assert r["lost"] == 3 and r["outage_s_estimate"] == 3 and r["success_pct"] == 85


@pytest.mark.parametrize("cmd", ["show run | redirect flash:x.cfg", "show run | tee flash:x", "show clock | append nvram:x"])
def test_output_redirection_refused(cmd):
    assert not is_allowed("r1", cmd, HOSTS)


def test_bootstrap_lines_skip_mode_changes_and_comments():
    from netdevops.console import bootstrap_lines
    from netdevops.render import render_bootstrap
    lines = bootstrap_lines(render_bootstrap("csw1"))
    assert "enable" not in lines and "write memory" not in lines and "end" not in lines
    assert any(l.startswith("hostname CSW1") for l in lines)
    assert any("no switchport" in l for l in lines)
    assert not any(l.lstrip().startswith("!") for l in lines)
