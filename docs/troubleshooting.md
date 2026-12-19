# Troubleshooting

**Cannot sign in on first start.** The first administrator is created from `ADMIN_PASSWORD` only when no user exists. Check `docker compose logs backend`. If the password was empty or shorter than 12 characters, set it and run `docker compose up -d backend`. If you changed `ADMIN_PASSWORD` after the first start, it has no effect; reset a password from another administrator, or remove the volume (`docker compose down -v`) to start over (this deletes all data).

**"Not authenticated" or redirected to the login page repeatedly.** The session expired (default 60 minutes). Behind HTTPS with `COOKIE_SECURE=true`, make sure you browse through HTTPS; over plain HTTP the browser drops the cookie.

**Header shows "Reconnecting (polling)".** The WebSocket cannot connect; the interface still refreshes every few seconds. Check that a front proxy forwards WebSocket upgrades on `/ws/`, and in development that `ALLOWED_ORIGINS` lists the frontend origin.

**Administration → System: collector "never started" or "stalled".** `docker compose logs collector`. The collector waits for the backend to be healthy.

**Every real device is offline / ICMP check "failed: ping failed: Operation not permitted".** The collector needs `NET_RAW` (already in `docker-compose.yml`). Rootless Docker or some hardened hosts block raw sockets. Test from the container: `docker compose exec collector ping -c1 <ip>`.

**Devices on the LAN are unreachable from the collector.** The collector is on a bridge network and reaches the LAN through NAT. From WSL this is often restricted. On a Linux host you can set `network_mode: host` for the collector (then remove its `networks`, and set `DB_HOST` to a published database address).

**SNMP shows "pending configuration".** `SNMP_COMMUNITY` is empty in `.env`. If it says "SNMP error", test from the collector: `docker compose exec collector snmpget -v2c -c <community> <ip> 1.3.6.1.2.1.1.3.0`.

**SSH shows "pending configuration" or "known_hosts … not readable".** Provide `secrets/ssh_key` and `secrets/known_hosts` (see [monitoring configuration](monitoring-configuration.md)) and restart the collector. "SSH error: …" usually means the host key is not in `known_hosts` or the key is not authorised.

**Zabbix "No Zabbix host has the interface address …".** The host in Zabbix must have an agent interface with exactly this IP address.

**An incident I resolved came back.** Detection is continuous: if the condition still exists, a new incident opens on the next check. Fix the cause (or clear the simulated fault) first.

**Port 8080 is already in use.** Set `HTTP_PORT` in `.env`.

**Reset everything.** `docker compose down -v && ./scripts/init-env.sh` (after removing `.env`).
