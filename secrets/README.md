# secrets/

Mounted read-only into the collector at `/run/secrets`. Nothing in this folder is committed to Git.

| File | Purpose |
|---|---|
| `ssh_key` | Private key used for SSH monitoring of Linux servers (`chmod 600`) |
| `known_hosts` | Host keys of the monitored servers: `ssh-keyscan -H 192.0.2.20 >> known_hosts` |

The collector refuses hosts that are not listed in `known_hosts`.
