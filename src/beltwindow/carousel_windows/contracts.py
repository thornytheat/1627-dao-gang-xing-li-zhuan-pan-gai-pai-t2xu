from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    case_id: str
    cohort: str
    calendar_day: int
    tick: int
    resource: str
    units: int
    estimate: float
    low: float | None
    high: float | None
    priority: float
    source: str
    status: str
    reason: str
    details: tuple[str, ...]
    next_step: str
    # 本组占盘上界（min）与据此向上取整的留位格数；转人工时为空。
    occupancy_bound: int | None = None
    # 最紧联程余量（min），用于额度排序时优先保护赶联程的航班。
    slack_minutes: float | None = None


@dataclass(frozen=True)
class Allocation:
    capacity: int
    used: int
    resource_use: dict[str, int]
    decisions: tuple[Request, ...]
