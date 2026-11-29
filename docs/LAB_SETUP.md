# Lab setup — from zero to a deployed network

## 0. Software (Windows)

> **Use VMware Workstation Pro for the GNS3 VM on recent Intel hybrid CPUs.** VirtualBox 7.2.2 and 7.2.8 crashed
> the GNS3 VM every ~15 min on an i7-13850HX (`Guru Meditation -2701`, nested paging). With VMware: GNS3 VM adapters
> host-only + NAT + a third adapter on a host-only VMnet with subnet 192.168.57.0/24 (DHCP off); the cloud uses **eth2**.
> Day-0 config is then automatic: `python nd.py bootstrap`.
| What | Notes |
|---|---|
| GNS3 **2.2.57** all-in-one | Keep Wireshark, skip the SolarWinds extras |
| GNS3 VM **2.2.57** (VirtualBox) | **Same version as the GUI.** Give it 8 GB RAM, 4 vCPU |
| VirtualBox 7.x | If WSL2 / Docker Desktop / Hyper-V is on, use the Hyper-V GNS3 VM or VMware Workstation Pro instead (nested virtualisation) |
| IOSv + IOSvL2 images | From the link in the course guide. IOSv: `vios-adventerprisek9-m…qcow2` + `IOSv_startup_config.img`; IOSvL2: `vios_l2-adventerprisek9-m…qcow2` |
| Python 3.12, Git, VS Code | Tick "Add python.exe to PATH" |

Check: GNS3 → Help → Setup Wizard → "Run appliances in a virtual machine" → the GNS3 VM shows green.

## 1. Templates (Edit → Preferences → QEMU VMs)
* **IOSv**: 512 MB RAM, **6 adapters**, adapter type e1000, name format `GigabitEthernet0/{0}`.
* **IOSvL2**: 768 MB RAM, 16 adapters (default).

## 2. Build the topology (project name: `gns3-ha-netdevops`)
Use the **exact node names** below (lower case is fine), because the chaos tests find nodes by name.

| Node | Template |
|---|---|
| ISP, R1, R2, FW1, FW2 | IOSv |
| CSW1, CSW2, ASW1 | IOSvL2 |
| PC1, SRV1, GUEST1 | VPCS |
| MGMT-SW | built-in Ethernet switch |
| MGMT-CLOUD | Cloud on the GNS3 VM, interface **eth0** (host-only network) |

Cable everything exactly as in [CABLING.md](CABLING.md). Every device's **Gi0/0 goes to MGMT-SW**,
and MGMT-SW goes to MGMT-CLOUD.

> Check your host-only network: in VirtualBox → Tools → Network, the host-only adapter is
> usually `192.168.57.1/24`. If yours is different, change `mgmt.subnet` and each `mgmt_ip` in the
> inventory, then re-render.

## 3. Day-0 bootstrap (once per device, about 10 minutes in total)
```powershell
python nd.py render
```
Start all nodes, open each console and paste `configs/bootstrap/<device>.txt`.
Then from Windows: `ssh netadmin@192.168.57.12` should work.
(Older OpenSSH clients may need `-o KexAlgorithms=+diffie-hellman-group14-sha1`.)

## 4. Day-1 deployment
```powershell
python nd.py deploy          # backup -> push -> 45 s settle -> live tests -> commit/rollback
python nd.py verify          # re-run live tests any time
```
VPCS: `PC1> ip dhcp` · `SRV1> ip 10.10.20.10/24 10.10.20.1` · `GUEST1> ip dhcp` · `PC1> ping 8.8.8.8`

## 5. Chaos tests
```powershell
python nd.py failover --node r1
python nd.py failover --node all     # ~15 min, results in results/failover.md
```

## 6. CI/CD on GitHub
1. Create a GitHub repo, then `git init`, commit and push. Stages 1–2 (lint, tests, Batfish) run on GitHub's servers.
2. Optional CD: repo → Settings → Actions → Runners → **New self-hosted runner** (Windows), and
   install it on the GNS3 PC with the extra label `gns3`. Add the secrets `NET_USER`, `NET_PASS`,
   `NET_ENABLE`, `NET_SNMP_RO` and `NET_HSRP_KEY`, plus the repository variable `LAB_RUNNER=true`.
   Every push to `main` then deploys to the lab automatically.

## 7. AI assistant (optional)
Install [Ollama](https://ollama.com), run `ollama pull qwen2.5:7b`, then:
```powershell
python nd.py ask "Which firewall is forwarding traffic right now and why?"
```

## Troubleshooting
| Symptom | Fix |
|---|---|
| Nodes boot very slowly | GNS3 VM has no KVM. Check the VM shows "KVM support available: True" |
| SSH timeout from Windows | MGMT-CLOUD on the wrong interface (must be the host-only one), or bootstrap not pasted |
| `% Invalid input` during deploy | Paste the line into the console to see which IOS feature your image lacks, then open an issue |
| OSPF stuck in EXSTART | MTU mismatch. Use the same adapter type on all nodes |
