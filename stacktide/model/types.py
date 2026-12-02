from dataclasses import dataclass


@dataclass(frozen=True)
class Pool:
    id: str
    cpu: int
    memory: int
    rate: int
    bandwidth: int
    blackouts: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class InputEdge:
    source: str
    size: int


@dataclass(frozen=True)
class InputGroup:
    id: str
    need: int
    sources: tuple[InputEdge, ...]


@dataclass(frozen=True)
class Step:
    id: str
    work: int
    cpu: int
    memory: int
    pools: tuple[str, ...]
    inputs: tuple[InputEdge, ...]
    release: int
    failures: int
    retries: int
    backoff: int
    groups: tuple[InputGroup, ...] = ()


@dataclass(frozen=True)
class Scenario:
    name: str
    pools: tuple[Pool, ...]
    steps: tuple[Step, ...]
    deadline: int
