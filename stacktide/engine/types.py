from dataclasses import dataclass


@dataclass(frozen=True)
class Transfer:
    step: str
    attempt: int
    source: str
    origin: str
    destination: str
    size: int
    ready: int
    start: int
    end: int
    group: str = None


@dataclass(frozen=True)
class Allocation:
    step: str
    attempt: int
    pool: str
    start: int
    end: int
    cpu: int
    memory: int
    outcome: str


@dataclass(frozen=True)
class Placement:
    pool: str
    start: int
    end: int
    release: int
    upstream: int
    data_ready: int
    transfers: tuple[Transfer, ...]
    constraints: tuple[tuple[str, int, int], ...]

    def order_key(self):
        return self.start, self.end, self.pool
