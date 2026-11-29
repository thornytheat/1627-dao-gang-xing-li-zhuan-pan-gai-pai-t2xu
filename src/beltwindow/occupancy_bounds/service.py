"""占盘时长预测上界：全场证据收缩 + 本组回放超时治理。

离线回放和线上试算必须调用本模块同一组函数，保证同一业务组得到完全一致的
留位上界。上界只用回放截止日（含）之前到达的回执估计；截止之后晚到的回执
留在隔离证据里，不影响当班上界。
"""

from collections import defaultdict
from math import ceil, isfinite

from ..settings import GROUPS
from .contracts import BoundBook, GroupBound, OccupancyReceipt, ReplayVerdict

TARGET_QUANTILE = 0.80          # 目标：至多两成回执超过留位上界
TIMEOUT_LIMIT = 0.20            # 可判定超时率超过两成转人工
MIN_DECIDABLE = 5               # 可判定回放少于该数，证据不足转人工
GRID_MINUTES = 15               # 转盘时窗以 15 分钟为一格
SHRINK_PRIOR_STRENGTH = 8.0     # 全场先验的等效样本量，样本越少越依赖全场

# 单侧 80% 置信对应的 t 分位点（df=1..30），df 更大时退化为正态分位。
_T80 = (
    3.0777, 1.8856, 1.6377, 1.5332, 1.4759,
    1.4398, 1.4149, 1.3968, 1.3830, 1.3722,
    1.3634, 1.3562, 1.3502, 1.3450, 1.3406,
    1.3368, 1.3334, 1.3304, 1.3277, 1.3253,
    1.3232, 1.3212, 1.3195, 1.3178, 1.3163,
    1.3150, 1.3137, 1.3125, 1.3114, 1.3104,
)
_Z80 = 1.2816


def percentile(values, coverage=TARGET_QUANTILE):
    """与回放评估一致的分位约定：ceil((n+1)*p) 秩，clip 到 [1,n]。"""
    ordered = sorted(values)
    if not ordered:
        return None
    rank = min(len(ordered), max(1, ceil((len(ordered) + 1) * coverage)))
    return ordered[rank - 1]


def _mad_scale(values):
    """中位数 + MAD 稳健尺度；常量或单样本时退化为有界尺度，避免除零。"""
    center = percentile(values, 0.5)
    deviations = [abs(v - center) for v in values]
    mad = percentile(deviations, 0.5)
    if mad is None or mad <= 1e-9:
        return center, 1.0
    return center, max(mad * 1.4826, 1e-6)


def _t80(df):
    if df <= 0:
        return _T80[0]
    if df <= len(_T80):
        return _T80[df - 1]
    return _Z80


def build_receipts(paired_rows, cutoff_day):
    """从回放配对记录构造占盘回执。

    回执确认日（available）晚于回放截止日的整笔剔除，不进入当班上界。
    occurred=False 的回执视为尚未卸完的删失记录。
    """
    receipts = []
    for row in paired_rows:
        late = row.available > cutoff_day
        if late:
            continue
        if not isfinite(row.actual) or row.actual < 0:
            raise ValueError("占盘时长回执必须是非负有限值")
        receipts.append(
            OccupancyReceipt(
                case_id=row.case_id,
                group=row.group,
                day=getattr(row, "day", None),
                duration=float(row.actual),
                finished=bool(row.occurred),
                arrived_late=False,
            )
        )
    return tuple(receipts)


def judge_receipt(receipt, bound_minutes):
    """单条回执按当班上界判定。

    已卸完：时长超过上界即超时，否则按时。
    未卸完：已耗时超过上界，按超时计；仍在上界内按未定（删失）处理，
    不计入超时率的分母。
    """
    if bound_minutes is None:
        return ReplayVerdict.PENDING
    if receipt.duration > bound_minutes:
        return ReplayVerdict.OVERDUE
    if receipt.finished:
        return ReplayVerdict.ON_TIME
    return ReplayVerdict.PENDING


def grid_units(bound_minutes, grid_minutes=GRID_MINUTES):
    """留位上界向上取整到完整格；放不下整格的备盘窗口直接不占额度。"""
    if bound_minutes is None or bound_minutes <= 0:
        return 0
    return max(1, ceil(bound_minutes / grid_minutes))


def estimate_group_bound(group_receipts, global_quantile, global_scale):
    """用全场证据收缩估计单个业务组的占盘上界。

    点估计与尺度都向全场先验收缩：本组样本越少，权重越偏向全场，避免
    小样本组照搬全场上界（撞窗）或被偶发短样本带偏（压不住超时）。
    单侧 t 余量只按「先验占比」施加——样本充足时上界贴近经验 80 分位，
    样本稀疏时才借全场尺度加宽，防止留宽上界挤掉赶联程的航班。
    """
    finished = [r.duration for r in group_receipts if r.finished]
    n = len(finished)
    if n == 0:
        return None
    local_q = percentile(finished)
    _, local_scale = _mad_scale(finished)
    weight = n / (n + SHRINK_PRIOR_STRENGTH)
    location = weight * local_q + (1.0 - weight) * global_quantile
    scale = weight * local_scale + (1.0 - weight) * global_scale
    margin = (1.0 - weight) * _t80(n - 1) * scale
    bound_minutes = max(1, ceil(location + margin))
    return {
        "bound_minutes": bound_minutes,
        "location": location,
        "scale": scale,
        "shrinkage": weight,
        "support": n,
    }


def bound_book(
    receipts,
    *,
    groups=GROUPS,
    target_quantile=TARGET_QUANTILE,
    timeout_limit=TIMEOUT_LIMIT,
    min_decidable=MIN_DECIDABLE,
    grid_minutes=GRID_MINUTES,
):
    """汇总全场证据并逐组给出留位上界与回放治理结论。"""
    visible = [r for r in receipts if not r.arrived_late]
    finished_all = [r.duration for r in visible if r.finished]
    if not finished_all:
        # 全场没有任何已卸完回执（如空批次）：不给出可自动占用的上界，
        # 所有组转人工，由后续登记/裁决环节拦截，而不是让试算直接崩溃。
        entries = {
            group: GroupBound(
                group=group,
                bound_minutes=0,
                location=0.0,
                scale=1.0,
                shrinkage=0.0,
                replay_total=sum(1 for r in visible if r.group == group),
                decidable=0,
                overdue=0,
                pending=sum(
                    1 for r in visible if r.group == group and not r.finished
                ),
                overdue_rate=None,
                manual_review=True,
                reasons=("NO_FINISHED_REPLAY",),
            )
            for group in groups
        }
        return BoundBook(
            global_quantile=0.0,
            global_scale=1.0,
            global_support=0,
            target_quantile=target_quantile,
            timeout_limit=timeout_limit,
            min_decidable=min_decidable,
            grid_minutes=grid_minutes,
            groups=entries,
        )
    global_quantile = percentile(finished_all, target_quantile)
    _, global_scale = _mad_scale(finished_all)

    by_group = defaultdict(list)
    for receipt in visible:
        by_group[receipt.group].append(receipt)

    entries = {}
    for group in groups:
        rows = by_group.get(group, [])
        estimate = estimate_group_bound(rows, global_quantile, global_scale)
        reasons = []
        if estimate is None:
            reasons.append("NO_FINISHED_REPLAY")
            entries[group] = GroupBound(
                group=group,
                bound_minutes=ceil(global_quantile),
                location=global_quantile,
                scale=global_scale,
                shrinkage=0.0,
                replay_total=len(rows),
                decidable=0,
                overdue=0,
                pending=sum(1 for r in rows if not r.finished),
                overdue_rate=None,
                manual_review=True,
                reasons=tuple(reasons),
            )
            continue

        bound_minutes = estimate["bound_minutes"]
        verdicts = [judge_receipt(r, bound_minutes) for r in rows]
        overdue = sum(1 for v in verdicts if v == ReplayVerdict.OVERDUE)
        pending = sum(1 for v in verdicts if v == ReplayVerdict.PENDING)
        decidable = len(rows) - pending
        if decidable < min_decidable:
            reasons.append("INSUFFICIENT_DECIDABLE_REPLAY")
        overdue_rate = overdue / decidable if decidable else None
        if overdue_rate is not None and overdue_rate > timeout_limit:
            reasons.append("REPLAY_OVERDUE_RATE")
        entries[group] = GroupBound(
            group=group,
            bound_minutes=bound_minutes,
            location=estimate["location"],
            scale=estimate["scale"],
            shrinkage=estimate["shrinkage"],
            replay_total=len(rows),
            decidable=decidable,
            overdue=overdue,
            pending=pending,
            overdue_rate=overdue_rate,
            manual_review=bool(reasons),
            reasons=tuple(reasons),
        )

    return BoundBook(
        global_quantile=global_quantile,
        global_scale=global_scale,
        global_support=len(finished_all),
        target_quantile=target_quantile,
        timeout_limit=timeout_limit,
        min_decidable=min_decidable,
        grid_minutes=grid_minutes,
        groups=entries,
    )
