| Date | Failed node | Scenario | Sent | Lost | Outage (~s) |
|---|---|---|---|---|---|
| 2026-11-29T22:50:19 | R1 | Edge router R1 fails (primary internet exit) | 1500 | 3 | 3 |
| 2026-11-29T22:55:41 | FW1 | Firewall FW1 fails (active firewall) | 1500 | 3 | 3 |
| 2026-11-29T23:00:11 | CSW1 | Core switch CSW1 fails (HSRP active for USERS) | 1500 | 12 | 12 |
| 2026-11-29T23:04:41 | R2 | Edge router R2 fails (standby - expect ~0 loss) | 1500 | 1 | 1 |
| 2026-11-29T23:09:05 | FW2 | Firewall FW2 fails (standby - expect ~0 loss) | 1500 | 0 | 0 |
