# Installation

## Requirements

- Docker Engine 24+ with the Compose plugin (v2)
- Ubuntu Server 22.04 or 24.04 (any Linux works), or Windows with WSL 2
- 2 GB of RAM and 5 GB of disk are enough for a demonstration

## Ubuntu Server

```bash
# Docker: https://docs.docker.com/engine/install/ubuntu/
sudo apt update && sudo apt install -y git openssl
git clone <your-repository-url> netwatch-noc && cd netwatch-noc
./scripts/init-env.sh
sudo docker compose up -d --build
sudo docker compose ps
```

`init-env.sh` writes `.env` (mode 600) with a random database password and JWT secret and prints the first administrator's password. It refuses to overwrite an existing `.env`.

Open http://localhost:8080 (see [Docker deployment](docker-deployment.md) for remote access).

## WSL 2

Use Docker Desktop with WSL integration enabled for your distribution, or install Docker Engine inside the distribution. Keep the project inside the Linux file system (`~/`), not under `/mnt/c`, for speed. Then follow the Ubuntu steps and browse to http://localhost:8080 from Windows.

Real monitoring from WSL is limited by its virtual network: ICMP and TCP checks to hosts on your LAN usually work through NAT, but SNMP replies and some LAN ranges may not. For serious monitoring run the stack on a Linux host with direct network access.

## First start

1. Sign in as `admin` with the printed password and change it under **Administration → Account**.
2. **Simulation → Load demo environment** creates 14 simulated devices (labelled SIMULATED).
3. **Devices → Register device** adds a real device. ICMP is always checked; see [Monitoring configuration](monitoring-configuration.md) for the optional checks.

## Development setup

```bash
# PostgreSQL for development and tests (any PostgreSQL 14+ works)
docker run -d --name nw-pg -e POSTGRES_PASSWORD=dev -e POSTGRES_USER=netwatch -e POSTGRES_DB=netwatch -p 5432:5432 postgres:16-alpine
docker exec nw-pg createdb -U netwatch netwatch_test

cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DB_PASSWORD=dev JWT_SECRET=$(openssl rand -hex 32) ADMIN_PASSWORD='a long dev password'
alembic upgrade head
uvicorn app.main:app --reload          # API on :8000
python -m app.collector                # collector (another terminal)

# tests: the integration tests DROP and recreate the schema of TEST_DB_NAME
TEST_DB_NAME=netwatch_test pytest

cd ../frontend
npm ci
NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws/events npm run dev     # :3000, proxies /api to :8000
```

When the frontend runs on port 3000 and the API on 8000, add `ALLOWED_ORIGINS=http://localhost:3000` to the backend environment so the WebSocket origin check accepts the browser.
