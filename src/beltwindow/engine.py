from pathlib import Path

from .arrival_manifests.service import known_labels, sample, stage
from .unload_factors.service import (
    encode,
    fit_audit,
    learn_bank,
    measure_sensitivity,
    ranges,
    reference_summary,
    trace,
)
from .belt_stump_ensemble.service import fit, forecast_card
from .connection_backtest.service import (
    backcheck,
    replay_receipts,
    score_card,
    split,
)
from .occupancy_bounds.service import bound_book, grid_units
from .terminal_shift.service import decide, readiness, review, shift_alerts
from .carousel_windows.service import (
    allocate,
    context,
    operational_check,
    quota,
    review_capacity,
    summarize_workload,
)
from .bag_handoff.service import compile_delivery
from .settings import DEFAULT_BUDGET, DEFAULT_DAY, FIELD_BOUNDS, CRITICAL_FIELDS
from dataclasses import asdict, replace

ROOT = Path(__file__).resolve().parents[2]


def plan(packet=None, *, as_of=DEFAULT_DAY, capacity=DEFAULT_BUDGET):
    if type(as_of) is not int or not 70 <= as_of <= 36_500:
        raise ValueError("快照日上午必须在第 70 日至第 36500 日之间")
    capacity = quota(capacity)
    packet = sample(ROOT) if packet is None else packet
    intake = stage(packet, as_of)
    bounds = split(as_of)
    training_snapshot = stage(packet, bounds.train_before - 1)
    bank = learn_bank(training_snapshot.observations, bounds.train_before)
    signals = [encode(row, bank) for row in intake.observations]
    history = [encode(row, bank) for row in training_snapshot.observations]
    model = fit(history, known_labels(training_snapshot, bounds.train_before - 1))
    assessment = backcheck(signals, intake, bounds, model)
    # 占盘上界只用回放截止日（快照前一日）前到达的回执，离线/线上同一函数。
    receipts = replay_receipts(signals, intake, bounds, model)
    occupancy = bound_book(receipts)
    # 候选只用在快照日已入账的单据，候选结果标签不参与得分。
    ready = [
        item for item in signals if bounds.validate_before <= item.record.day <= as_of
    ]
    shifts = review(history, ready)
    current_groups = {}
    historic_groups = {}
    for row in ready:
        current_groups.setdefault(row.record.group, []).append(row)
    for row in history:
        historic_groups.setdefault(row.record.group, []).append(row)
    decisions = []
    details = {}
    for signal in ready:
        rules = decide(signal, shifts, assessment.test_passed, history)
        estimate = score_card(model, assessment, signal)
        fields = signal.record.reported
        filled = {
            key: (max(lo, 0.0) if key in CRITICAL_FIELDS else (lo + hi) / 2)
            if fields.get(key) is None
            else fields[key]
            for key, (lo, hi) in FIELD_BOUNDS.items()
        }
        operative_score = estimate.estimate if rules.allowed else estimate.prior
        operating = operational_check(filled, operative_score)
        local = context(
            signal,
            current_groups[signal.record.group],
            historic_groups.get(signal.record.group, []),
            operative_score,
        )
        if rules.allowed and (operating["requires_operator"] or local["decision"]):
            reasons = tuple(
                note for note in (operating["reason"], local["decision"]) if note
            )
            rules = replace(rules, allowed=False, reasons=reasons, source="incumbent")
        decisions.append((estimate, rules))
        group_bound = occupancy.groups.get(signal.record.group)
        details[signal.record.case_id] = {
            **trace(signal),
            "trained_estimate": estimate.estimate,
            "incumbent_estimate": estimate.prior,
            "trust_reasons": list(rules.reasons),
            "used_source": rules.source,
            "occupancy_bound": {
                "bound_minutes": group_bound.bound_minutes,
                "grid_units": (
                    grid_units(group_bound.bound_minutes, occupancy.grid_minutes)
                    if group_bound is not None
                    else None
                ),
                "manual_review": group_bound.manual_review if group_bound else None,
                "reasons": list(group_bound.reasons) if group_bound else [],
                "overdue_rate": group_bound.overdue_rate if group_bound else None,
                "decidable": group_bound.decidable if group_bound else None,
                "shrinkage": round(group_bound.shrinkage, 6)
                if group_bound
                else None,
            },
            "operational_check": operating,
            "operating_context": local,
            "sensitivity": measure_sensitivity(signal, bank, ("transfer", "free_slot")),
        }
    result = allocate(decisions, capacity, as_of, occupancy)
    return compile_delivery(
        snapshot=as_of,
        plan=result,
        intake=intake,
        assessment=assessment,
        drift=shifts,
        model=forecast_card(model, ready, bank),
        signals={
            "ranges": ranges(ready),
            "reference_coverage": fit_audit(ready, bank),
            "reference_scale": reference_summary(bank),
            "shift_alerts": shift_alerts(shifts),
            "shift_coverage": readiness(shifts),
            "occupancy_bounds": {
                "target_quantile": occupancy.target_quantile,
                "timeout_limit": occupancy.timeout_limit,
                "min_decidable": occupancy.min_decidable,
                "grid_minutes": occupancy.grid_minutes,
                "global_quantile": round(occupancy.global_quantile, 6),
                "global_scale": round(occupancy.global_scale, 6),
                "global_support": occupancy.global_support,
                "groups": {
                    name: asdict(entry) for name, entry in occupancy.groups.items()
                },
            },
            "workload_review": summarize_workload(result.decisions, details),
            "capacity_review": review_capacity(result),
        },
        details=details,
    )
