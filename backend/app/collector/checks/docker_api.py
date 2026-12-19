from urllib.parse import urlparse

import httpx

from app.collector.results import ContainerReading


def validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("docker_url must be an http(s) URL, e.g. http://socket-proxy:2375")
    return url.rstrip("/")


def parse_containers(payload: list[dict]) -> list[ContainerReading]:
    return [
        ContainerReading(
            container_id=str(item.get("Id", ""))[:12],
            name=(item.get("Names") or ["?"])[0].lstrip("/")[:200],
            image=str(item.get("Image", ""))[:300],
            state=str(item.get("State", "unknown"))[:32],
            status_text=str(item.get("Status", ""))[:200],
        )
        for item in payload
    ]


def collect(url: str, client: httpx.Client | None = None) -> list[ContainerReading]:
    base = validate_url(url)
    owns = client is None
    client = client or httpx.Client(timeout=5)
    try:
        response = client.get(f"{base}/containers/json", params={"all": "true"})
        response.raise_for_status()
        return parse_containers(response.json())
    except httpx.HTTPError as error:
        raise RuntimeError(f"Docker API error: {type(error).__name__}") from error
    finally:
        if owns:
            client.close()
