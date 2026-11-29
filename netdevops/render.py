"""Render device configurations from the source of truth with Jinja2."""
from __future__ import annotations

import ipaddress
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .model import ROOT, load_hosts, load_network, secrets, svi_ip

TEMPLATES = ROOT / "templates"
CONFIGS = ROOT / "configs"


# ---- Jinja filters -------------------------------------------------------
def f_ip(cidr: str) -> str:
    return str(ipaddress.ip_interface(cidr).ip)


def f_mask(cidr: str) -> str:
    return str(ipaddress.ip_interface(cidr).netmask)


def f_network(cidr: str) -> str:
    return str(ipaddress.ip_interface(cidr).network.network_address)


def f_wildcard(cidr: str) -> str:
    return str(ipaddress.ip_interface(cidr).network.hostmask)


def f_host(cidr: str, n: int) -> str:
    """n-th host address of the network that contains cidr."""
    return str(ipaddress.ip_interface(cidr).network.network_address + n)


def environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        undefined=StrictUndefined,      # a missing variable is a CI failure
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(
        ip=f_ip, mask=f_mask, network=f_network, wildcard=f_wildcard, nth_host=f_host
    )
    env.globals["svi_ip"] = svi_ip
    return env


def context(name: str, hosts: dict, net: dict, sec: dict) -> dict:
    h = hosts[name]
    return {"name": name, "h": h, "net": net, "hosts": hosts, "sec": sec}


def render_host(name: str, hosts=None, net=None, sec=None) -> str:
    hosts = hosts or load_hosts()
    net = net or load_network()
    sec = sec or secrets()
    tpl = environment().get_template(f"{hosts[name]['role']}.j2")
    text = tpl.render(**context(name, hosts, net, sec))
    # collapse blank lines produced by template logic
    lines = [ln.rstrip() for ln in text.splitlines()]
    out, prev_blank = [], False
    for ln in lines:
        blank = ln == ""
        if not (blank and prev_blank):
            out.append(ln)
        prev_blank = blank
    return "\n".join(out).strip() + "\n"


def render_bootstrap(name: str, hosts=None, net=None, sec=None) -> str:
    hosts = hosts or load_hosts()
    net = net or load_network()
    sec = sec or secrets()
    tpl = environment().get_template("bootstrap.j2")
    return tpl.render(**context(name, hosts, net, sec))


def render_all(out_dir: Path = CONFIGS) -> dict[str, Path]:
    hosts, net, sec = load_hosts(), load_network(), secrets()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bootstrap").mkdir(exist_ok=True)
    written = {}
    for name in hosts:
        path = out_dir / f"{name}.cfg"
        path.write_text(render_host(name, hosts, net, sec), encoding="utf-8")
        (out_dir / "bootstrap" / f"{name}.txt").write_text(
            render_bootstrap(name, hosts, net, sec), encoding="utf-8"
        )
        written[name] = path
    return written
