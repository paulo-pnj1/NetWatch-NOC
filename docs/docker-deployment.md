# Docker deployment

## Services and ports

Only the gateway publishes a port: `${BIND_ADDRESS}:${HTTP_PORT}` (default `127.0.0.1:8080`). The database sits on an `internal` network with no route to the outside. The collector has its own `monitor` network, which is the only one used to reach monitored equipment.

All application containers drop every Linux capability (`cap_drop: ALL`) and run with `no-new-privileges`. The collector adds only `NET_RAW`, which `ping` needs.

## Remote access

The platform has authentication, but the gateway speaks plain HTTP. Choose one:

- **SSH tunnel** (simplest): `ssh -L 8080:127.0.0.1:8080 user@server`, then browse to http://localhost:8080.
- **HTTPS reverse proxy** in front of the gateway (Caddy, nginx, Traefik). Terminate TLS there, forward to `127.0.0.1:8080` including WebSocket upgrades on `/ws/`, and set `COOKIE_SECURE=true` in `.env`. Only then set `BIND_ADDRESS=0.0.0.0` if the proxy runs on another host, and restrict the port with a firewall.

Example Caddyfile for the front proxy:

```
noc.example.com {
	reverse_proxy 127.0.0.1:8080
}
```

## Monitoring secrets

```bash
cp ~/.ssh/netwatch_monitor secrets/ssh_key && chmod 600 secrets/ssh_key
ssh-keyscan -H 192.0.2.20 >> secrets/known_hosts
docker compose up -d collector
```

SNMP community, Zabbix and SMTP settings go in `.env`. See [Monitoring configuration](monitoring-configuration.md).

## Docker monitoring

```bash
docker compose --profile docker-monitoring up -d
```

starts a read-only Docker socket proxy. Register the Docker host as a device, enable the **Docker** check and set the Docker API URL to `http://docker-socket-proxy:2375`.

## Operations

```bash
docker compose ps                      # status
docker compose logs -f collector       # follow a service
docker compose pull && docker compose up -d --build     # update
docker compose down                    # stop, keep data
docker compose down -v                 # stop and DELETE all data
```

Backup and restore:

```bash
docker compose exec -T db pg_dump -U netwatch netwatch | gzip > netwatch-$(date +%F).sql.gz
gunzip -c netwatch-2026-01-01.sql.gz | docker compose exec -T db psql -U netwatch netwatch
```

Metrics older than `METRICS_RETENTION_DAYS` (default 7) are deleted hourly. Incidents, alerts and the audit log are kept.

## Hardening checklist

- Keep `BIND_ADDRESS=127.0.0.1` unless TLS is in front; set `COOKIE_SECURE=true` behind HTTPS.
- Change the first administrator's password and create named users; use the Operator role for day-to-day work.
- Use a dedicated read-only account for SSH monitoring and a read-only SNMP community or SNMPv3 view.
- Restrict `secrets/` to the deploying user (`chmod 700 secrets`).
- Back up PostgreSQL and test the restore.
