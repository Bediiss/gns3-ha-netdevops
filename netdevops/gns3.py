"""Minimal GNS3 controller REST client (works with API v2 and v3).

v2 (GNS3 2.2.x): no auth by default, endpoints under /v2.
v3 (GNS3 3.x):   JWT auth (POST /v3/access/users/authenticate), endpoints under /v3.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

import requests

from .model import _load_dotenv


def _local_server_credentials() -> tuple[str, str] | None:
    """GNS3 2.2 protects its local server with HTTP basic auth; the random
    user/password it generated live in %APPDATA%\\GNS3\\2.2\\gns3_server.ini."""
    _load_dotenv()   # GNS3_USER / GNS3_PASSWORD may live in .env
    if os.environ.get("GNS3_USER") and os.environ.get("GNS3_PASSWORD"):
        return os.environ["GNS3_USER"], os.environ["GNS3_PASSWORD"]
    roots = [os.environ.get("APPDATA", ""), str(Path.home() / ".config")]
    for root in roots:
        for ver in ("2.2", ""):
            ini = Path(root) / "GNS3" / ver / "gns3_server.ini"
            if ini.is_file():
                cp = configparser.ConfigParser()
                cp.read(ini, encoding="utf-8")
                if cp.has_section("Server") and cp.getboolean("Server", "auth", fallback=False):
                    return cp.get("Server", "user", fallback=""), cp.get("Server", "password", fallback="")
    return None


class GNS3:
    def __init__(self, url: str | None = None, project: str | None = None):
        self.url = (url or os.environ.get("GNS3_URL", "http://127.0.0.1:3080")).rstrip("/")
        self.project_name = project or os.environ.get("GNS3_PROJECT", "gns3-ha-netdevops")
        self.s = requests.Session()
        self.api = self._detect()
        self.project_id = self._project_id()

    def _detect(self) -> str:
        r = self.s.get(f"{self.url}/v3/version", timeout=5)
        if r.ok:
            user = os.environ.get("GNS3_USER", "admin")
            pwd = os.environ.get("GNS3_PASSWORD", "admin")
            tok = self.s.post(
                f"{self.url}/v3/access/users/authenticate",
                json={"username": user, "password": pwd},
                timeout=10,
            )
            tok.raise_for_status()
            self.s.headers["Authorization"] = f"Bearer {tok.json()['access_token']}"
            return "v3"
        creds = _local_server_credentials()
        if creds:
            self.s.auth = creds
        self.s.get(f"{self.url}/v2/version", timeout=5).raise_for_status()
        return "v2"

    def _get(self, path: str):
        r = self.s.get(f"{self.url}/{self.api}{path}", timeout=15)
        r.raise_for_status()
        return r.json()

    def _post(self, path: str, body: dict | None = None):
        r = self.s.post(f"{self.url}/{self.api}{path}", json=body or {}, timeout=60)
        r.raise_for_status()
        return r.json() if r.content else None

    def _project_id(self) -> str:
        for p in self._get("/projects"):
            if p["name"] == self.project_name:
                if p.get("status") != "opened":
                    self._post(f"/projects/{p['project_id']}/open")
                return p["project_id"]
        raise LookupError(f"GNS3 project '{self.project_name}' not found (set GNS3_PROJECT)")

    def nodes(self) -> dict[str, dict]:
        return {n["name"].lower(): n for n in self._get(f"/projects/{self.project_id}/nodes")}

    def node_id(self, name: str) -> str:
        nodes = self.nodes()
        if name.lower() not in nodes:
            raise LookupError(f"node '{name}' not in project; nodes: {sorted(nodes)}")
        return nodes[name.lower()]["node_id"]

    def stop(self, name: str):
        return self._post(f"/projects/{self.project_id}/nodes/{self.node_id(name)}/stop")

    def start(self, name: str):
        return self._post(f"/projects/{self.project_id}/nodes/{self.node_id(name)}/start")

    def console(self, name: str) -> tuple[str, int]:
        """(host, port) of a node's telnet console."""
        node = self.nodes()[name.lower()]
        host = node.get("console_host") or ""
        if host in ("", "0.0.0.0", "::"):
            comp = self._get(f"/computes/{node['compute_id']}")
            host = comp.get("host") or "127.0.0.1"
        return host, int(node["console"])

    def status(self, name: str) -> str:
        return self.nodes()[name.lower()]["status"]
