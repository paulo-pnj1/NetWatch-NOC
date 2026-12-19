# Monitoring configuration

Register a real device under **Devices → Register device**. Every real device gets ICMP checks. Optional checks are enabled per device; the interface shows each check's last result (ok, failed with the reason, or **pending** configuration) on the device page.

A real device that does not answer ICMP is reported as unreachable, and its other checks are skipped for that cycle. If a host blocks ICMP, allow echo requests from the collector.

## ICMP (always on)

The collector runs `ping` (3 packets) and stores latency, packet loss and an availability sample. The collector container has `NET_RAW` for this. A device is `offline` after `FAILURE_THRESHOLD` consecutive failures (default 2).

## TCP services

On a device page, add monitored services (name and port). A service that does not accept a TCP connection raises a "service not responding" incident.

## SNMP (routers, switches, firewalls, servers)

Enable the **SNMP** check, and set `SNMP_COMMUNITY` in `.env` (SNMP v2c; the community is shared by all devices). Collected: uptime, interface names, operational status, speed, and in/out rates computed from 64-bit octet counters. Total traffic and bandwidth utilization are derived from the interfaces.

Enable SNMP on the device with a read-only community and restrict the source to the collector, for example on Linux (`/etc/snmp/snmpd.conf`):

```
rocommunity <community> <collector-ip>
```

SNMP v3 is not implemented yet.

## SSH (Linux servers)

Enable the **SSH** check. Collected: CPU, RAM, highest disk usage, uptime and network interfaces, from `/proc` and `df` through one fixed script.

1. Create an unprivileged account on the server (no sudo needed): `sudo adduser --disabled-password netwatch`
2. Create a key pair, authorise the public key for that account, and put the private key at `secrets/ssh_key`.
3. Add the server's host key: `ssh-keyscan -H <ip> >> secrets/known_hosts`. Unknown host keys are **refused**.
4. In the device form set the SSH user (default `netwatch`) and port (default 22).
5. `docker compose up -d collector`

## Docker API

Run `docker compose --profile docker-monitoring up -d`, enable the **Docker** check on the Docker host's device, and set the Docker API URL to `http://docker-socket-proxy:2375`. Collected: every container with image and state, plus running and total counts. For a remote host, expose a read-only proxy there and use its URL; do not expose the raw Docker socket over TCP.

## Zabbix (Windows servers)

Windows servers are monitored through an existing Zabbix server with the Zabbix agent installed on them (Zabbix 6.4 or later).

1. In Zabbix create an API token for a read-only user.
2. Set `ZABBIX_URL` (for example `https://zabbix.example.com`) and `ZABBIX_TOKEN` in `.env`.
3. Enable the **Zabbix** check on the Windows device. The host is matched by its interface IP address.

Default item keys: `system.cpu.util`, `vm.memory.utilization`, `vfs.fs.size[C:,pused]`, `system.uptime`. Override the disk key per device with **Zabbix disk key**. Values older than 5 minutes are ignored.

## Thresholds

**Administration → Thresholds**: CPU, RAM and disk (default 90%), latency (default 150 ms) and packet loss (default 5%). Changes apply from the next check. Severities: unreachable device is Critical; CPU, RAM, disk and packet loss are High (Critical from 97%, packet loss from 50%); latency is Medium; a stopped service is High.

Incidents close automatically when the condition clears. Resolving an incident by hand while the condition persists does not suppress detection: a new incident opens on the next check.

## Notifications

Set in `.env` and run `docker compose up -d`:

- **Telegram**: `TELEGRAM_BOT_TOKEN` (from @BotFather) and `TELEGRAM_CHAT_ID`.
- **Email**: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TO` (comma separated). STARTTLS is used.
- `NOTIFY_MIN_SEVERITY` (default `high`) sets the lowest severity that is sent.
- Simulated alerts are not sent unless `NOTIFY_SIMULATED=true`, and are always prefixed `[SIMULATED]`.

**Administration → System** shows which channels are configured and has a **Send test notification** button.
