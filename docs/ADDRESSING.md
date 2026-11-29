# Addressing plan (generated - `python nd.py docs`)

## VLANs

| VLAN | Name | Subnet | HSRP VIP | CSW1 | CSW2 | Active | DHCP |
|---|---|---|---|---|---|---|---|
| 10 | USERS | 10.10.10.0/24 | 10.10.10.1 | 10.10.10.2/24 | 10.10.10.3/24 | CSW1 | split-scope |
| 20 | SERVERS | 10.10.20.0/24 | 10.10.20.1 | 10.10.20.2/24 | 10.10.20.3/24 | CSW2 | static |
| 30 | GUEST | 10.10.30.0/24 | 10.10.30.1 | 10.10.30.2/24 | 10.10.30.3/24 | CSW2 | split-scope |

## Devices

| Device | Role | Mgmt IP | Router-ID |
|---|---|---|---|
| ISP | isp | 192.168.57.11 | - |
| R1 | edge | 192.168.57.12 | 10.255.255.1 |
| R2 | edge | 192.168.57.13 | 10.255.255.2 |
| FW1 | firewall | 192.168.57.14 | 10.255.255.11 |
| FW2 | firewall | 192.168.57.15 | 10.255.255.12 |
| CSW1 | core | 192.168.57.16 | 10.255.255.21 |
| CSW2 | core | 192.168.57.17 | 10.255.255.22 |
| ASW1 | access | 192.168.57.18 | - |

## BGP

ISP AS 65000 <-> CORP AS 65010 (ISP sends default only, CORP announces nothing; NAT overload on R1/R2).

