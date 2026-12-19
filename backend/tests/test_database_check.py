import time

from app.db import session


def test_slow_database_is_reported_down_within_the_deadline(monkeypatch) -> None:
    calls = []

    def slow_query() -> bool:
        calls.append(1)
        time.sleep(0.5)
        return True

    monkeypatch.setattr(session, "_query_database", slow_query)
    monkeypatch.setattr(session, "CHECK_DEADLINE_SECONDS", 0.1)

    started = time.monotonic()
    assert session.database_is_reachable() is False
    assert session.database_is_reachable() is False
    assert time.monotonic() - started < 0.4
    assert len(calls) == 1  # the running check was reused
