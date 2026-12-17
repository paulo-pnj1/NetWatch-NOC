# NetWatch NOC

**Monitor. Detect. Respond.**

Network operations and infrastructure monitoring platform.

> **Status: Phase 1 of 8.** The platform skeleton and its health checks work.
> Nothing is monitored yet and no metrics, real or simulated, are produced.

![Phase 1 status page](docs/phase1-status.png)

## Quick start

Requires Docker Engine with the Compose plugin.

```bash
cp .env.example .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
docker compose up -d --build
```

- Status page: http://localhost:8080
- API documentation: http://localhost:8080/api/docs

The gateway listens on `127.0.0.1` only, because authentication arrives in Phase 7.
For a remote server use an SSH tunnel: `ssh -L 8080:127.0.0.1:8080 user@server`.

The database password is applied when the volume is first created. Changing it
in `.env` afterwards does not change it in PostgreSQL.

## Development

```bash
# backend (needs a reachable PostgreSQL and DB_PASSWORD set)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload

# frontend
cd frontend
npm ci && npm run dev
```

## Roadmap

| Phase | Scope | State |
|---|---|---|
| 1 | Architecture and infrastructure | Done |
| 2 | Backend and database | Next |
| 3 | Monitoring integrations | Planned |
| 4 | Frontend dashboard | Planned |
| 5 | Incidents and alerts | Planned |
| 6 | Network topology | Planned |
| 7 | Authentication and security | Planned |
| 8 | Testing and deployment | Planned |

See [docs/architecture.md](docs/architecture.md).
