#!/usr/bin/env bash
# Creates .env from .env.example with freshly generated secrets. Refuses to overwrite an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env ] && { echo ".env already exists; not touching it." >&2; exit 1; }
cp .env.example .env
chmod 600 .env
admin_password=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" .env
sed -i "s|^JWT_SECRET=.*|JWT_SECRET=$(openssl rand -hex 32)|" .env
sed -i "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=${admin_password}|" .env
echo "Created .env"
echo "First administrator: admin / ${admin_password}   (change it after signing in)"
