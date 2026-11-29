from math import ceil

from ..occupancy_bounds.service import grid_units
from ..settings import ACTION_LABEL, FIELD_BOUNDS
from .contracts import Request


def project_request(card, gate, calendar_day=None, bound_book=None) -> Request:
    record = card.signal.record
    values = {
        key: record.reported[key]
        if record.reported.get(key) is not None
        else (lo + hi) / 2
        for key, (lo, hi) in FIELD_BOUNDS.items()
    }
    transfer = values["transfer"]
    minutes = values["minutes"]
    free_slot = values["free_slot"]
    announced = values["announced"]
    score = card.estimate if gate.allowed else card.prior
    blocked = announced >= 1 or free_slot < 18
    priority = max(0, score - free_slot * 0.47) * (1 + transfer / max(minutes, 12))
    group_entry = bound_book.groups.get(record.group) if bound_book else None
    occupancy_bound = bound_book.bound_for(record.group) if bound_book else None
    # 留位按本组占盘上界向上取整到完整 15 分钟格；没有可用上界时退回点估计。
    if occupancy_bound is not None:
        units = grid_units(occupancy_bound, bound_book.grid_minutes)
    else:
        units = max(1, min(5, ceil(score / 23)))
    status = "candidate"
    reason = "RULE_ELIGIBLE"
    details = ()
    if blocked and all(
        record.reported.get(k) is not None for k in ("free_slot", "announced")
    ):
        # 已广播的航班照常锁定，不参与额度重排。
        status, reason, details = "held", "BUSINESS_LOCK", ("已广播或候选转盘时窗过短",)
    elif bound_book is not None and group_entry is not None and group_entry.manual_review:
        status, reason, details = "manual", "OCCUPANCY_REPLAY_REVIEW", group_entry.reasons
    elif not gate.allowed:
        status, reason, details = "manual", "TRUST_REVIEW", gate.reasons
    elif priority <= 0:
        status, reason, details = "monitor", "BELOW_ACTION", ("预计收益未达到处置阈值",)
    if status == "candidate" and units * 15 > free_slot:
        # 备盘时窗放不下上界所需的整格：不占额度，留待人工或下一班。
        status, reason, details = (
            "held",
            "WINDOW_TOO_SHORT",
            ("完整作业时长超过许可窗口",),
        )
    if status == "candidate" and record.clock + units > 96:
        status, reason, details = "held", "CROSS_SHIFT", ("作业跨过本班日边界",)
    return Request(
        record.case_id,
        record.group,
        record.day if calendar_day is None else calendar_day,
        record.clock,
        record.group,
        units,
        round(score, 7),
        card.lower if gate.allowed else None,
        card.upper if gate.allowed else None,
        round(priority, 7),
        gate.source,
        status,
        reason,
        details,
        ACTION_LABEL,
        occupancy_bound,
        round(minutes, 7),
    )


def resource_limit(day_budget: int) -> int:
    return max(1, day_budget // 2)
