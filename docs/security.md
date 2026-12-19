# Security

## Model

- **Authentication:** JWT (HS256, fixed algorithm, required `exp`/`iat`/`sub`) with a signing secret of at least 32 characters, supplied by `JWT_SECRET`. The web interface keeps the token in an `HttpOnly`, `SameSite=Strict` cookie (`Secure` with `COOKIE_SECURE=true`); API clients may use a Bearer token.
- **CSRF:** cookie-authenticated state-changing requests must carry `X-NetWatch-CSRF: 1`, which a cross-site form or image cannot set. The WebSocket checks the `Origin` header.
- **Passwords:** Argon2id, minimum 12 characters. Unknown users cost the same time as known ones, and a locked or unknown account gets the same response as a wrong password.
- **Lockout:** 5 failed logins lock an account for 5 minutes.
- **Authorization:** Administrator and Operator roles are enforced on the server for every endpoint. The last active administrator cannot be demoted or disabled.
- **Audit:** sign-ins (successful and failed), user, device, link, service, threshold, simulation and incident actions are recorded with user, target and client address. Passwords and tokens are never recorded.
- **Secrets:** only environment variables and files mounted from `secrets/`. `.env` and `secrets/*` are excluded from Git. Credentials for monitored devices are never stored in the database.
- **Network:** the database is on an internal Docker network; only the gateway publishes a port, bound to `127.0.0.1` by default. Containers drop all capabilities (the collector keeps `NET_RAW`).
- **Headers:** `X-Content-Type-Options`, `X-Frame-Options: DENY`, referrer and permissions policies, and a Content-Security-Policy for the interface.
- **SSH monitoring:** host keys must be present in `known_hosts`; unknown hosts are rejected. The remote script is fixed.
- **Input:** validated by Pydantic; SQL through the ORM or bound parameters; the `ping` argument is validated as an IP address before use.

## Known limitations

- Sessions are not revocable before expiry (a changed password does not end other sessions). Keep `SESSION_MINUTES` short.
- The login lockout is per account; there is no per-address rate limit. Put a rate-limiting proxy in front if the service is exposed.
- No HTTPS in the bundled gateway: terminate TLS in a front proxy.
- The CSP allows inline scripts and styles because Next.js emits them without nonces.
- SNMP v2c sends the community in clear text and the net-snmp tools receive it as a command-line argument inside the collector container. Use SNMPv3-capable deployments and network restrictions where this matters (v3 is not implemented).
- A Docker API URL is administrator-supplied and is requested by the collector; only administrators can set it.
- No multi-factor authentication.
