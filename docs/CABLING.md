# Cabling plan (generated - `python nd.py docs`)

| Device | Interface | Peer | Peer interface | IP | Type |
|---|---|---|---|---|---|
| ISP | GigabitEthernet0/1 | R1 | GigabitEthernet0/1 | 203.0.113.1/30 | routed |
| ISP | GigabitEthernet0/2 | R2 | GigabitEthernet0/1 | 203.0.113.5/30 | routed |
| R1 | GigabitEthernet0/2 | R2 | GigabitEthernet0/2 | 10.255.0.1/30 | routed |
| R1 | GigabitEthernet0/3 | FW1 | GigabitEthernet0/1 | 10.255.1.1/30 | routed |
| R1 | GigabitEthernet0/4 | FW2 | GigabitEthernet0/1 | 10.255.1.5/30 | routed |
| R2 | GigabitEthernet0/3 | FW1 | GigabitEthernet0/2 | 10.255.1.9/30 | routed |
| R2 | GigabitEthernet0/4 | FW2 | GigabitEthernet0/2 | 10.255.1.13/30 | routed |
| FW1 | GigabitEthernet0/3 | FW2 | GigabitEthernet0/3 | 10.255.2.1/30 | routed |
| FW1 | GigabitEthernet0/4 | CSW1 | GigabitEthernet0/1 | 10.255.3.1/30 | routed |
| FW1 | GigabitEthernet0/5 | CSW2 | GigabitEthernet0/1 | 10.255.3.5/30 | routed |
| FW2 | GigabitEthernet0/4 | CSW1 | GigabitEthernet0/2 | 10.255.3.9/30 | routed |
| FW2 | GigabitEthernet0/5 | CSW2 | GigabitEthernet0/2 | 10.255.3.13/30 | routed |
| CSW1 | GigabitEthernet0/3 | CSW2 | GigabitEthernet0/3 | - | LACP Po1 trunk |
| CSW1 | GigabitEthernet1/0 | CSW2 | GigabitEthernet1/0 | - | LACP Po1 trunk |
| CSW1 | GigabitEthernet1/1 | ASW1 | GigabitEthernet0/1 | - | trunk |
| CSW2 | GigabitEthernet1/1 | ASW1 | GigabitEthernet0/2 | - | trunk |
| ASW1 | GigabitEthernet0/3 | PC1 (VPCS) | e0 | DHCP (VLAN 10) | access |
| ASW1 | GigabitEthernet1/0 | SRV1 (VPCS) | e0 | static 10.10.20.10/24 gw 10.10.20.1 (VLAN 20) | access |
| ASW1 | GigabitEthernet1/1 | GUEST1 (VPCS) | e0 | DHCP (VLAN 30) | access |
| ISP | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.11/24 | OOB mgmt |
| R1 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.12/24 | OOB mgmt |
| R2 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.13/24 | OOB mgmt |
| FW1 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.14/24 | OOB mgmt |
| FW2 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.15/24 | OOB mgmt |
| CSW1 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.16/24 | OOB mgmt |
| CSW2 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.17/24 | OOB mgmt |
| ASW1 | GigabitEthernet0/0 | MGMT-SW | any | 192.168.57.18/24 | OOB mgmt |

**GNS3 adapters:** set IOSv nodes R1, R2, FW1, FW2 to **6** network adapters (Gi0/0-Gi0/5); IOSvL2 has 16 by default.
