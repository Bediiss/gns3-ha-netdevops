# High-Availability Enterprise Network — built as code, validated by CI, tested by chaos

> *Création d'une infrastructure réseau professionnelle haute disponibilité avec GNS3* —
> FST Tunis, Réseaux CISCO. Authors: **Bedis Kouki** and **Mohamed Anas Maghrebi**.

A three-tier enterprise network with **no single point of failure**, where every configuration
is generated from a YAML source of truth, **validated by a CI pipeline (including simulated
failures) before deployment**, deployed automatically with **auto-rollback**, and continuously
proven by **chaos tests** that kill devices and measure the outage. A **read-only AI assistant**
troubleshoots the live network in natural language.

## Architecture

```mermaid
graph TD
    ISP["ISP — AS 65000<br/>8.8.8.8 / 1.1.1.1"]
    R1["R1 — Edge (primary)<br/>eBGP + NAT"]
    R2["R2 — Edge (backup)<br/>eBGP + NAT"]
    FW1["FW1 — Zone-Based FW<br/>(primary path)"]
    FW2["FW2 — Zone-Based FW<br/>(backup path)"]
    CSW1["CSW1 — L3 Core<br/>HSRP active V10"]
    CSW2["CSW2 — L3 Core<br/>HSRP active V20/V30"]
    ASW1["ASW1 — Access"]
    ISP ---|eBGP+BFD| R1
    ISP ---|eBGP+BFD| R2
    R1 --- R2
    R1 --- FW1
    R1 --- FW2
    R2 --- FW1
    R2 --- FW2
    FW1 --- FW2
    FW1 --- CSW1
    FW1 --- CSW2
    FW2 --- CSW1
    FW2 --- CSW2
    CSW1 ===|LACP Po1| CSW2
    CSW1 --- ASW1
    CSW2 --- ASW1
    ASW1 --- PC1["PC1 · VLAN 10 USERS"]
    ASW1 --- SRV1["SRV1 · VLAN 20 SERVERS"]
    ASW1 --- G1["GUEST1 · VLAN 30 GUEST"]
```

| Tier | Redundancy mechanism | Failure detection |
|---|---|---|
| Internet edge | Dual eBGP sessions, **conditional default** into OSPF (R1 metric 10, R2 metric 20) | BFD 750 ms × 3 |
| Firewall | Two zone-based firewalls, OSPF costs force one symmetric path (FW1), FW2 hot standby | BFD / OSPF |
| Core | HSRPv2 per VLAN with **load sharing** (CSW1 active V10, CSW2 active V20/30), STP root aligned with HSRP, tracking of the default route | HSRP 1/3.5 s, OSPF 1/4 s |
| Core interconnect | LACP port-channel (2 links) | LACP |
| Access | Dual-homed uplinks, Rapid-PVST+ | RSTP |
| Services | **Split-scope DHCP** on both cores | — |
| Management | Out-of-band network, SSH-only, ACL-protected VTY/SNMP, central syslog | — |

Full tables: [docs/ADDRESSING.md](docs/ADDRESSING.md) · [docs/CABLING.md](docs/CABLING.md) (generated from the inventory).

### Design choices (and their honest limits)
* **Firewalls are Cisco IOSv with Zone-Based Firewall.** That keeps the entire network in one config
  language that Batfish can model, so the firewall policy and its failover can be **validated in
  CI**. Limitation: session state is not synchronised between FW1 and FW2. Existing TCP sessions
  re-establish after a failover, but new sessions work right away. Stateful failover would need
  ASAv / pfSense (pfsync) and is listed in the roadmap.
* **Deterministic primary path** (R1 → FW1) instead of ECMP: a stateful firewall needs both
  directions of a flow to go through the same box.
* **BFD everywhere it matters.** In GNS3, a stopped node does *not* bring its neighbour's link
  down, exactly like a fibre cut through a media converter in real life. Without BFD or
  fast hellos, OSPF would need 40 s to notice.

## NetDevOps pipeline

```mermaid
graph LR
    A[git push] --> B[YAML lint]
    B --> C[Source-of-truth tests<br/>links · IPs · redundancy rules · AI guardrails]
    C --> D[Render configs<br/>Jinja2]
    D --> E[Batfish<br/>parse · OSPF/BGP · reachability]
    E --> F[Batfish failure simulation<br/>R1 · FW1 · CSW1 · double failures]
    F --> G[Deploy to GNS3<br/>self-hosted runner]
    G --> H{Live tests}
    H -->|pass| I[write memory<br/>= new known-good]
    H -->|fail| J[configure replace<br/>auto-rollback]
    I --> K[Chaos tests<br/>kill nodes · measure outage]
```

| Stage | Tooling | What it proves |
|---|---|---|
| Source of truth | `inventory/*.yaml` | One place describes the whole network |
| Pre-flight tests | pytest (`tests/unit`) | Both ends of every link agree, no duplicate IPs, every tier is redundant, path is deterministic, no hard-coded secrets |
| Rendering | Jinja2 + StrictUndefined | Configs are reproducible; a missing variable fails the build |
| Validation | **Batfish** (`validation/batfish_checks.py`) | Configs parse, OSPF/BGP sessions come up, users reach the Internet, **and still do after R1, FW1, CSW1 or two devices fail**, guest isolation holds |
| Deployment | Netmiko, parallel (`nd.py deploy`) | Backup → push → live tests → commit, or **automatic rollback** to the last known-good |
| Live tests | pytest (`tests/live`) | OSPF FULL counts, BGP established, HSRP roles, LACP, end-to-end ping, path through FW1 |
| Chaos | GNS3 REST API (`nd.py failover`) | Real convergence time per failure |

## Failover results (measured)

Measured with `python nd.py failover`: a continuous ping from the USERS VLAN to 8.8.8.8 while the
GNS3 API powers a device off (1 lost echo ≈ 1 s of outage).

| Failed node | Role | Echoes sent | Lost | Outage |
|---|---|---|---|---|
| R1 | Primary edge router (BGP + NAT) | 1500 | 3 | **~3 s** |
| FW1 | Active firewall | 1500 | 3 | **~3 s** |
| CSW1 | Core switch, HSRP active for VLAN 10 | 1500 | 12 | **~12 s** |
| R2 | Standby edge router | 1500 | 1 | ~1 s |
| FW2 | Standby firewall | 1500 | 0 | **0 s** |

**Reading the numbers.** Router and firewall failures are caught by BFD (750 ms × 3) and OSPF
reroutes in about 3 s. Standby devices carry no user traffic, so losing them costs at most one echo (an OSPF recalculation) — proof that
the primary path is deterministic. The core switch takes longer because, in GNS3, a powered-off
node does not bring its neighbour's link down: the access switch must wait for Rapid-STP BPDUs to
time out (~6 s) before unblocking its uplink to CSW2, on top of the HSRP hold time (3.5 s). On real
hardware the link-down event makes RSTP converge in under a second, which would bring this
scenario close to the HSRP hold time.

## AI assistant — "ask the network" (read-only)

```powershell
python nd.py ask "PC1 in VLAN 10 cannot reach the internet, why?"
```
The LLM investigates by requesting commands, which the tool runs over SSH and feeds back.
It then returns the root cause with evidence and a suggested fix.
**Safety by design:** commands go through an allowlist (`show`, `ping` and `traceroute` only;
no `| redirect`, no `;`). Devices must exist in the inventory, secrets are redacted before
anything leaves the network, and the guardrails are unit-tested in CI.
It works with any OpenAI-compatible endpoint; the default is a local **Ollama** model, so it
runs free and nothing leaves the PC.

## Run it

```powershell
git clone <your-repo> ; cd gns3-ha-netdevops
python -m venv .venv ; .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # set your own passwords
python nd.py render             # configs/ + configs/bootstrap/
python nd.py docs               # cabling + addressing tables
pytest                          # pre-flight tests
```
Then follow [docs/LAB_SETUP.md](docs/LAB_SETUP.md) to build the topology in GNS3.

## Roadmap
- [ ] Stateful firewall failover (ASAv failover or pfSense CARP + pfsync)
- [ ] Telemetry (SNMP/syslog → Prometheus/Loki/Grafana) + anomaly detection on interface counters
- [ ] AI change proposals: the LLM opens a pull request and the pipeline above is the guardrail
- [ ] IPv6 dual-stack
