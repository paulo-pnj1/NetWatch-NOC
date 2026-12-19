# Testing

```bash
cd backend && TEST_DB_NAME=netwatch_test pytest     # integration tests recreate the schema of TEST_DB_NAME
cd frontend && npm run build && npm run typecheck
```

CI (`.github/workflows/ci.yml`) runs both against a PostgreSQL service and validates the Compose file.

## What the automated tests cover

- Incident rules, thresholds, severity, hysteresis (offline only after consecutive failures), automatic resolution, de-duplication, and that other incidents are not closed by stale data during an outage.
- Authentication, cookie flags, CSRF, lockout, Bearer tokens, role permissions, user management, audit log content.
- Device CRUD, validation, real/simulated separation at the database level, history protection, services, links.
- Simulation, fault injection, incident and alert workflows, dashboard and time series queries.
- Collector cycle with real and simulated devices, pruning, notification delivery and failure handling, first-administrator bootstrap, WebSocket authentication, origin check and event delivery.
- Parsers for ping, SNMP, SSH output, Docker and Zabbix responses, using captured or constructed data.
- Migrations: upgrade, downgrade, and models-versus-migrations check.

A browser test (Playwright) signs in, loads the demo, injects failures and walks every page; the screenshots in `docs/screenshots` come from it. The topology reflected an injected failure in about 0.8 s without a page reload.

## Not verified against live systems

These parts are implemented and unit-tested with captured or constructed data, but were **not exercised against real equipment** during development, and may need adjustment for your devices:

- ICMP through the real `ping` binary (its output parser is tested; the container build installs `iputils-ping`).
- SNMP against real devices (net-snmp output formats vary slightly by version and device).
- SSH collection against a real server.
- Zabbix API against a real Zabbix server (written for Zabbix 6.4+).
- Docker API through the socket proxy, and the `docker-socket-proxy` profile.
- Telegram and SMTP delivery to real services (tested with fakes).
- The final Docker images and the Compose stack for this version (the Compose file is validated; the images build the same way as the earlier phases).
