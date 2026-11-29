from collections import defaultdict
from math import isfinite

REVIEW_NAME = "联程转盘时段压差"
IMPACT_NAME = "联程积压强度/件每分钟"
HEADROOM_NAME = "改派后时隙余量/min"
OVERRIDE_NOTE = "联程剩余不足，采用现场快速转运确认"


def operational_check(readings, estimate):
    """转盘时窗要计入通行与下货组容量，已经广播的行李继续沿用既定转盘。"""
    bags = readings["bags"]
    transfer = readings["transfer"]
    loaders = readings["loaders"]
    minutes = readings["minutes"]
    walk = readings["walk"]
    free_slot = readings["free_slot"]
    impact = transfer / max(1.0, minutes - walk) + bags / (max(loaders, 1) * 70)
    headroom = free_slot - estimate - walk * 0.35
    override = bool(transfer >= 38 and minutes < walk + 15)
    if not isfinite(impact) or not isfinite(headroom):
        raise ValueError("业务复核的观测量超出计算范围")
    return {
        "name": REVIEW_NAME,
        "impact_label": IMPACT_NAME,
        "headroom_label": HEADROOM_NAME,
        "impact": round(impact, 6),
        "headroom": round(headroom, 6),
        "requires_operator": override,
        "reason": OVERRIDE_NOTE if override else "",
    }


def summarize_workload(actions, evidence):
    distribution = defaultdict(
        lambda: {
            "selected_impact": 0.0,
            "selected": 0,
            "tight_window": 0,
            "needs_operator": 0,
        }
    )
    for action in actions:
        branch = distribution[action.cohort]
        current = evidence[action.case_id]["operational_check"]
        if action.status == "allocated":
            branch["selected"] += 1
            branch["selected_impact"] += current["impact"]
            if current["headroom"] < 0:
                branch["tight_window"] += 1
        if current["requires_operator"]:
            branch["needs_operator"] += 1
    return {
        name: {**data, "selected_impact": round(data["selected_impact"], 4)}
        for name, data in sorted(distribution.items())
    }
