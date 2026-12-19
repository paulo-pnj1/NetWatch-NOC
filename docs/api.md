# API

Base path `/api/v1`. Interactive documentation (OpenAPI) at `/api/docs`.

## Authentication

- Browser: `POST /auth/login` sets an `HttpOnly`, `SameSite=Strict` cookie. State-changing requests that use the cookie must send the header `X-NetWatch-CSRF: 1` (the web interface does).
- Scripts: use the `access_token` from the login response as `Authorization: Bearer <token>`. Bearer requests need no CSRF header.
- Sessions last `SESSION_MINUTES` (60). After 5 failed logins an account is locked for 5 minutes.

```bash
TOKEN=$(curl -s localhost:8080/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"..."}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -s -H "Authorization: Bearer $TOKEN" localhost:8080/api/v1/dashboard/summary
```

## Roles

| Capability | Operator | Administrator |
|---|---|---|
| View everything except users and audit log | yes | yes |
| Acknowledge and resolve incidents and alerts, create incidents | yes | yes |
| Inject simulated failures | yes | yes |
| Register, edit, delete devices; services; links; thresholds | no | yes |
| Load or remove the simulated environment | no | yes |
| Users, audit log, test notifications | no | yes |

## Endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/health/live`, `/health/ready` | Public. `ready` queries PostgreSQL (503 when down). |
| POST | `/auth/login`, `/auth/logout`, `/auth/change-password` | |
| GET | `/auth/me` | |
| GET POST PATCH | `/users`, `/users/{id}` | Administrator. Cannot remove the last active administrator. |
| GET POST | `/devices` | Filters `data_source`, `device_type`, `status`, `limit`, `offset` |
| GET PATCH DELETE | `/devices/{id}` | Delete returns 409 when the device has history. |
| GET POST DELETE | `/devices/{id}/services[/{service_id}]` | |
| GET | `/devices/{id}/interfaces`, `/containers` | |
| GET | `/devices/{id}/metrics?name=&hours=` | Bucketed time series |
| GET | `/dashboard/summary`, `/dashboard/timeseries?name=&hours=&data_source=` | |
| GET | `/topology`; POST `/topology/links`; DELETE `/topology/links/{id}` | |
| GET POST | `/incidents`, `/incidents/{id}`, `.../acknowledge`, `.../resolve` | Resolve requires notes. |
| GET POST | `/alerts`, `/alerts/{id}/acknowledge`, `.../resolve` | |
| GET POST DELETE | `/simulation/faults`, `/simulation/seed`, `/simulation`, `/simulation/devices/{id}/fault` | Faults only on simulated devices. |
| GET PUT | `/system/thresholds` | PUT is Administrator only. |
| GET | `/system/status` | Collector heartbeat and integration status. |
| POST | `/system/notifications/test` | 409 when no channel is configured. |
| GET | `/audit-logs` | Administrator. Filters `action` (prefix), `username`. |

Metric names: `cpu_percent`, `ram_percent`, `disk_percent`, `latency_ms`, `packet_loss_percent`, `traffic_in_bps`, `traffic_out_bps`, `bandwidth_percent`, `uptime_seconds`, `icmp_up`, `containers_running`, `containers_total`.

## Data source

`data_source` is `real` or `simulated`. It is required when creating a device and cannot be changed. Real and simulated devices cannot be linked, and simulated faults are rejected for real devices.

## WebSocket

`/ws/events` requires the session cookie and a same-origin `Origin` header (or one listed in `ALLOWED_ORIGINS`). The server sends small messages such as `{"type": "devices"}`, `{"type": "incidents"}`, `{"type": "alerts"}`, `{"type": "topology"}`; clients refetch the data they show. The connection closes when the session expires.
