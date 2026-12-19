# NetWatch NOC

**Monitor. Detect. Respond.**

A Network Operations Center platform: it monitors network devices, Linux and Windows servers and Docker hosts, detects problems automatically, raises incidents and alerts, notifies by Telegram and email, and draws the infrastructure as a live topology.

![Dashboard](docs/screenshots/02-dashboard.png)

| Topology with a failed switch | Incident management |
|---|---|
| ![Topology](docs/screenshots/06-topology-failure.png) | ![Incidents](docs/screenshots/08-incidents.png) |

## What it does

- **Monitoring (real):** ICMP latency and packet loss, SNMP interfaces and bandwidth, SSH metrics for Linux servers (CPU, RAM, disk, uptime, interfaces), Docker container state through the Docker API, TCP service checks, and Windows server metrics through the Zabbix API.
- **Detection:** an incident engine opens incidents when a device is unreachable, CPU, RAM or disk exceed their thresholds (90% by default), latency or packet loss exceed configurable thresholds, or a monitored service stops answering. Incidents close automatically when the condition clears.
- **Response:** five severities, acknowledgement, resolution notes, incident and alert history, Telegram and email notifications.
- **Visibility:** live dashboard (WebSocket), trends, server health, device management, interactive topology where a failed device and its links turn red immediately.
- **Security:** JWT sessions in HttpOnly cookies, Argon2 password hashing, Administrator and Operator roles, login lockout, CSRF protection, audit log, secrets only in environment variables.
- **Demo mode:** a simulated environment of 14 devices with failure injection, always labelled **SIMULATED**.

## Real data and simulated data

Every device, metric, incident and alert carries a `data_source` of `real` or `simulated`, enforced by the database (a composite foreign key makes it impossible to attach a simulated metric to a real device). The interface labels simulated items with a violet **SIMULATED** badge, shows a banner when they are on screen, and a global All / Real / Simulated filter separates them. Simulated alerts are not sent to Telegram or email unless `NOTIFY_SIMULATED=true`. Integrations that are not configured show **pending configuration**; no value is ever invented for them.

## Quick start

Requires Docker Engine with the Compose plugin (Ubuntu Server, or WSL 2 with Docker).

```bash
./scripts/init-env.sh          # creates .env with random secrets and prints the admin password
docker compose up -d --build
```

Open http://localhost:8080 and sign in as `admin`. Then open **Simulation → Load demo environment** to see the platform working without any real devices, and inject failures.

The gateway listens on `127.0.0.1` only. For a remote server use an SSH tunnel (`ssh -L 8080:127.0.0.1:8080 user@server`) or put HTTPS in front (see [Docker deployment](docs/docker-deployment.md)).

## Documentation

| | |
|---|---|
| [Architecture](docs/architecture.md) | Services, data model, event flow, design decisions |
| [Installation](docs/installation.md) | Ubuntu Server, WSL, development setup |
| [Docker deployment](docs/docker-deployment.md) | Compose, HTTPS, backups, updates |
| [Monitoring configuration](docs/monitoring-configuration.md) | ICMP, SNMP, SSH, Docker, Zabbix, notifications, thresholds |
| [API](docs/api.md) | Endpoints, authentication, WebSocket |
| [Demonstration scenarios](docs/demo-scenarios.md) | Guided walkthroughs for demos and interviews |
| [Security](docs/security.md) | Security model and known limitations |
| [Testing](docs/testing.md) | What is tested, and what has not been verified |
| [Troubleshooting](docs/troubleshooting.md) | Common problems |

## Technology

Next.js, React, TypeScript, Tailwind CSS, Recharts, React Flow · Python, FastAPI, SQLAlchemy, Alembic, WebSockets · PostgreSQL (including LISTEN/NOTIFY) · Docker Compose, Caddy · net-snmp, Paramiko, Zabbix API, Docker Engine API.

## Development phases

| Phase | Scope | State |
|---|---|---|
| 1 | Architecture and infrastructure | Done |
| 2 | Backend and database | Done |
| 3 | Monitoring integrations | Done (see [testing](docs/testing.md) for what was verified against live systems) |
| 4 | Frontend dashboard | Done |
| 5 | Incident and alert management | Done |
| 6 | Network topology | Done |
| 7 | Authentication and security | Done |
| 8 | Testing and deployment | Done |

## Licence

MIT. See [LICENSE](LICENSE).
