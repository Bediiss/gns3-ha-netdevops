"""Load the source of truth (inventory/*.yaml) and secrets."""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "inventory"

# Lab defaults so CI can render configs without real secrets.
# For the real lab put your own values in a .env file (never commit it).
SECRET_DEFAULTS = {
    "NET_USER": "netadmin",
    "NET_PASS": "Lab-Only-Change-Me1",
    "NET_ENABLE": "Lab-Only-Enable-Me1",
    "NET_SNMP_RO": "lab-ro-community",
    "NET_HSRP_KEY": "lab-hsrp-key",
}


def _load_dotenv() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def secrets() -> dict:
    _load_dotenv()
    return {k: os.environ.get(k, v) for k, v in SECRET_DEFAULTS.items()}


def load_network() -> dict:
    return yaml.safe_load((INVENTORY / "network.yaml").read_text(encoding="utf-8"))


def load_hosts() -> dict:
    return yaml.safe_load((INVENTORY / "hosts.yaml").read_text(encoding="utf-8"))


def svi_ip(vlan: dict, host_octet: int) -> str:
    net = ipaddress.ip_network(vlan["subnet"])
    return f"{net.network_address + host_octet}/{net.prefixlen}"


def routed_links(hosts: dict) -> list[tuple[str, dict]]:
    """All routed point-to-point interfaces as (host, interface) pairs."""
    out = []
    for name, h in hosts.items():
        for itf in h.get("interfaces", []):
            out.append((name, itf))
    return out


def find_interface(hosts: dict, host: str, ifname: str) -> dict | None:
    for itf in hosts.get(host, {}).get("interfaces", []):
        if itf["name"] == ifname:
            return itf
    return None


def all_ips(hosts: dict, net: dict) -> list[tuple[str, str, str]]:
    """(host, interface, ip/prefix) for every unique address we configure."""
    out = []
    for name, h in hosts.items():
        out.append((name, "GigabitEthernet0/0", f"{h['mgmt_ip']}/24"))
        for lb in h.get("loopbacks", []):
            out.append((name, lb["name"], lb["ip"]))
        if h.get("router_id"):
            out.append((name, "Loopback0", f"{h['router_id']}/32"))
        for itf in h.get("interfaces", []):
            out.append((name, itf["name"], itf["ip"]))
        if h.get("core_transit"):
            ct = h["core_transit"]
            out.append((name, f"Vlan{ct['vlan']}", ct["ip"]))
        if h["role"] == "core":
            for v in net["vlans"]:
                out.append((name, f"Vlan{v['id']}", svi_ip(v, h["svi_host"])))
        if h.get("probe"):
            out.append((name, f"Vlan{h['probe']['vlan']}", h["probe"]["ip"]))
    return out
