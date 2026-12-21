"""Isolated failback model. Never connects to a route provider or validates OAuth."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Evidence:
    issuer: str
    resource: str
    client: str
    checked_at: datetime
    status_ready: bool
    read_succeeded: bool


class MemoryRoute:
    def __init__(self, destination: str, version: int):
        self.destination, self.version = destination, version
        self.writes = 0

    def compare_and_swap(self, expected_version: int, expected_destination: str, destination: str) -> bool:
        if self.version != expected_version or self.destination != expected_destination:
            return False
        self.destination = destination
        self.version += 1
        self.writes += 1
        return True


def switch(route: MemoryRoute, evidence: Evidence | None, *, issuer: str, resource: str,
           client: str, destination: str, expected_destination: str, expected_version: int,
           now: datetime) -> bool:
    """Models conditions only. Evidence is caller-supplied and is not trusted proof."""
    if (type(route) is not MemoryRoute or not all((issuer, resource, client, destination, expected_destination))
            or destination == expected_destination or type(expected_version) is not int or expected_version < 0):
        return False
    if evidence is None or now.tzinfo is None or evidence.checked_at.tzinfo is None:
        return False
    age = now.astimezone(timezone.utc) - evidence.checked_at.astimezone(timezone.utc)
    if (age < timedelta(0) or age > timedelta(minutes=15)
            or evidence.issuer != issuer or evidence.resource != resource
            or evidence.client != client or not evidence.status_ready or not evidence.read_succeeded):
        return False
    return route.compare_and_swap(expected_version, expected_destination, destination)
