"""Windows (and any Zabbix-monitored) host metrics through the Zabbix API.

Requires Zabbix 6.4+ (API tokens, Bearer authentication) and a Zabbix agent on the host.
"""

import time

import httpx

from app.models.enums import MetricName

DEFAULT_KEYS = {
    MetricName.CPU_PERCENT: "system.cpu.util",
    MetricName.RAM_PERCENT: "vm.memory.utilization",
    MetricName.DISK_PERCENT: "vfs.fs.size[C:,pused]",
    MetricName.UPTIME_SECONDS: "system.uptime",
}
MAX_AGE_SECONDS = 300


def _call(client: httpx.Client, url: str, token: str, method: str, params: dict):
    response = client.post(
        f"{url.rstrip('/')}/api_jsonrpc.php",
        json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    body = response.json()
    if "error" in body:
        raise RuntimeError(f"Zabbix API error: {body['error'].get('data') or body['error'].get('message')}"[:200])
    return body["result"]


def collect(
    url: str, token: str, ip: str, disk_key: str | None = None, client: httpx.Client | None = None,
    now: float | None = None,
) -> dict[MetricName, float]:
    keys = dict(DEFAULT_KEYS)
    if disk_key:
        keys[MetricName.DISK_PERCENT] = disk_key
    now = time.time() if now is None else now
    owns = client is None
    client = client or httpx.Client(timeout=8)
    try:
        interfaces = _call(client, url, token, "hostinterface.get", {"output": ["hostid"], "filter": {"ip": [ip]}})
        if not interfaces:
            raise RuntimeError(f"No Zabbix host has the interface address {ip}")
        items = _call(client, url, token, "item.get", {
            "output": ["key_", "lastvalue", "lastclock"], "hostids": interfaces[0]["hostid"],
            "filter": {"key_": list(keys.values())},
        })
    except httpx.HTTPError as error:
        raise RuntimeError(f"Zabbix connection error: {type(error).__name__}") from error
    finally:
        if owns:
            client.close()
    by_key = {item["key_"]: item for item in items}
    result: dict[MetricName, float] = {}
    for metric, key in keys.items():
        item = by_key.get(key)
        if not item or now - int(item.get("lastclock", 0)) > MAX_AGE_SECONDS:
            continue  # missing or stale values are left out, never invented
        try:
            result[metric] = float(item["lastvalue"])
        except ValueError:
            continue
    return result
