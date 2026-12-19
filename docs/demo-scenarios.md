# Demonstration scenarios

Sign in as an administrator and open **Simulation → Load demo environment**. Everything below uses **SIMULATED** devices; the interface labels them as such.

## 1. A switch fails

1. Open **Topology**: a firewall, two routers, three switches, servers, a Docker host and workstations, all online.
2. In another tab, **Simulation**: inject `down` on `dist-sw-01`.
3. Back in the topology (no reload): the switch turns red with a critical marker and its links turn red and dashed, in under a second. The header shows `13/14 online` and one incident.
4. **Incidents**: "dist-sw-01 is unreachable" (Critical). Acknowledge it, write a resolution note and resolve it.
5. Clear the fault on the Simulation page: the device returns online.

Note: if you resolve an incident while the fault is still active, detection opens it again on the next cycle. Clear the cause first.

## 2. Resource exhaustion

Inject `cpu_high` on `db-srv-01`, `ram_high` on `web-srv-01`, `disk_high` on `file-srv-01`. Each raises a High (or Critical above 97%) incident. The **Dashboard** server health table shows the bars turning red and the incident column. Clear the faults: the incidents resolve themselves with the note "Resolved automatically".

## 3. Network quality

Inject `high_latency` and `packet_loss` on a router. The device page shows the latency and loss trends. Change the latency threshold under **Administration → Thresholds** and watch incidents follow it.

## 4. Service failure

Inject `service_down` on `web-srv-01`: the nginx service goes down and an incident is raised. See the service list on the device page.

## 5. Roles and audit

Create an Operator under **Administration → Users**, sign in as that user: device management, simulation setup, users and audit are not available. Back as administrator, open **Audit log**: every sign-in (including failures), device change, fault injection and incident action is recorded with user and address.

## 6. Notifications

Configure Telegram or email, use **Administration → System → Send test notification**, set `NOTIFY_SIMULATED=true`, and inject a failure to receive a `[SIMULATED]` alert.

## 7. Real monitoring

Register a real device (for example your router) with the ICMP check, and optionally SNMP or SSH. Switch the global filter to **Real** to see only measured data.
