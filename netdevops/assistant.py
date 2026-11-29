"""Read-only AI troubleshooting assistant ("ask the network").

The LLM never gets write access: it can only request commands that match a
strict allowlist (show / ping / traceroute), on devices from the inventory.
Outputs are redacted before being sent to the model.

Works with any OpenAI-compatible endpoint:
  - Ollama (default, local & free):  LLM_BASE_URL=http://localhost:11434/v1  LLM_MODEL=qwen2.5:7b
  - OpenAI / OpenRouter / Groq ...:  set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY
"""
from __future__ import annotations

import json
import os
import re

import requests

from .devices import show
from .model import load_hosts, load_network

# one single-line command, starting with a read-only verb; no output redirection
ALLOWED = re.compile(r"^(show|ping|traceroute)[ \t]+[\w \t./:|-]+$", re.IGNORECASE)
FORBIDDEN = re.compile(r"\|\s*(redirect|tee|append)\b|[;\n\r]", re.IGNORECASE)
REDACT = re.compile(r"\b(secret|password|key-string|community)\b.*$", re.IGNORECASE | re.MULTILINE)
MAX_STEPS = 5
MAX_CMDS_PER_STEP = 8
MAX_CHARS_PER_OUTPUT = 4000


def topology_summary() -> str:
    hosts, net = load_hosts(), load_network()
    lines = ["Devices:"]
    for name, h in hosts.items():
        links = ", ".join(f"{i['name']}->{i['peer']} ({i['ip']})" for i in h.get("interfaces", []))
        lines.append(f"- {name} role={h['role']} platform={h['platform']} links: {links or 'L2 only'}")
    lines.append("VLANs: " + ", ".join(f"{v['id']} {v['name']} {v['subnet']} VIP {v['vip']} active={v['primary']}" for v in net["vlans"]))
    lines.append(
        "Design: eBGP ISP<->R1/R2 (default route only, BFD); OSPF area 0 everywhere inside with BFD; "
        "R1 default metric 10 preferred over R2 (20); FW1 path cost 10, FW2 path cost 100 (standby); "
        "Zone-based firewall INSIDE->OUTSIDE inspect; HSRPv2 on CSW1/CSW2 with tracking of the default route; "
        "NAT overload on R1/R2; GUEST VLAN 30 isolated by ACL on the SVIs."
    )
    return "\n".join(lines)


SYSTEM = """You are a senior network engineer troubleshooting a Cisco lab running in GNS3.
You can ONLY observe the network by asking for read-only commands.
Reply with a single JSON object, nothing else, in one of these two forms:
  {"commands": [{"device": "<name>", "command": "show ..."}], "reasoning": "<why>"}
  {"answer": "<root cause, evidence (quote the outputs), and the exact fix to apply>"}
Rules: devices must come from the topology; commands must start with show, ping or traceroute;
at most 8 commands per step; give a final answer within 5 steps.

Topology:
"""


def _llm(messages: list[dict]) -> str:
    base = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "qwen2.5:7b")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['LLM_API_KEY']}"
    r = requests.post(
        f"{base}/chat/completions",
        headers=headers,
        json={"model": model, "messages": messages, "temperature": 0.1,
              "response_format": {"type": "json_object"}},
        timeout=300,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def is_allowed(device: str, command: str, hosts: dict) -> bool:
    return device in hosts and bool(ALLOWED.match(command.strip())) and not FORBIDDEN.search(command)


def redact(text: str) -> str:
    return REDACT.sub(lambda m: f"{m.group(1)} <redacted>", text)


def ask(question: str, verbose: bool = True) -> str:
    hosts = load_hosts()
    messages = [
        {"role": "system", "content": SYSTEM + topology_summary()},
        {"role": "user", "content": question},
    ]
    for step in range(1, MAX_STEPS + 1):
        reply = _parse_json(_llm(messages))
        messages.append({"role": "assistant", "content": json.dumps(reply)})
        if "answer" in reply:
            return reply["answer"]
        outputs = []
        for c in reply.get("commands", [])[:MAX_CMDS_PER_STEP]:
            dev, cmd = str(c.get("device", "")).lower(), str(c.get("command", ""))
            if not is_allowed(dev, cmd, hosts):
                outputs.append(f"[{dev}] {cmd}\nREFUSED: not in the read-only allowlist")
                continue
            if verbose:
                print(f"  step {step}: {dev}# {cmd}")
            try:
                out = redact(show(dev, cmd))[:MAX_CHARS_PER_OUTPUT]
            except Exception as exc:  # noqa: BLE001
                out = f"ERROR: {exc}"
            outputs.append(f"[{dev}] {cmd}\n{out}")
        messages.append({"role": "user", "content": "Command outputs:\n\n" + "\n\n".join(outputs)})
    messages.append({"role": "user", "content": "Step limit reached. Give your final JSON answer now."})
    return _parse_json(_llm(messages)).get("answer", "No answer produced.")
