from dataclasses import dataclass


# 回放回执的三种判定：
# - ON_TIME   已卸完且完成时长不超过上界
# - OVERDUE   已卸完且超过上界；或尚未卸完、当前已耗时长已超过上界
# - PENDING   尚未卸完且当前已耗时仍在上界内（删失，超时率统计不计入）
@dataclass(frozen=True)
class ReplayVerdict:
    ON_TIME = "ON_TIME"
    OVERDUE = "OVERDUE"
    PENDING = "PENDING"


@dataclass(frozen=True)
class OccupancyReceipt:
    """一条进入回放的占盘回执。

    duration 为回执记录的时长（min）。finished=True 表示已卸完；
    finished=False 表示回放截止时仍在卸，duration 是已耗时（删失值）。
    arrived_late=True 表示回执在回放截止日之后才到，不参与当班上界。
    """

    case_id: str
    group: str
    day: int
    duration: float
    finished: bool
    arrived_late: bool = False


@dataclass(frozen=True)
class GroupBound:
    group: str
    # 留位用的占盘时长预测上界，单位 min，向上取整到分钟。
    bound_minutes: int
    # 收缩后的组内点估计与尺度，仅作证据展示。
    location: float
    scale: float
    shrinkage: float
    replay_total: int          # 截止前进入回放的回执数（含未定）
    decidable: int             # 可判定回执数（已卸完 + 已超时的未定）
    overdue: int               # 其中判超时的回执数
    pending: int               # 仍在上界内的未定回执数
    overdue_rate: float | None
    manual_review: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class BoundBook:
    # 全场（所有组汇总）80 分位与稳健尺度，作为小样本组的借用证据。
    global_quantile: float
    global_scale: float
    global_support: int
    target_quantile: float
    timeout_limit: float
    min_decidable: int
    grid_minutes: int
    groups: dict[str, GroupBound]

    def bound_for(self, group: str) -> int | None:
        entry = self.groups.get(group)
        if entry is None or entry.manual_review:
            return None
        return entry.bound_minutes
