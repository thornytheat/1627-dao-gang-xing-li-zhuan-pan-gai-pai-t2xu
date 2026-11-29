from collections import defaultdict
from dataclasses import replace

from ..arrival_manifests.service import known_labels
from ..belt_stump_ensemble.service import score
from ..occupancy_bounds.service import build_receipts
from ..settings import METRIC_LABEL, TARGET
from .contracts import Assessment, Folds, Paired, ScoreCard
from .evaluation import apply_calibration, calibrate, evaluate, percentile


def split(as_of):
    return Folds(as_of - 63, as_of - 34, as_of - 11, as_of)


def paired(signals, intake, after, before, reference_day, model):
    labels = known_labels(intake, reference_day)
    return [
        Paired(
            item.record.case_id,
            item.record.group,
            labels[item.record.case_id].value,
            score(model, item),
            score(model, item, baseline=True),
            labels[item.record.case_id].occurred,
            labels[item.record.case_id].available,
            item.record.day,
        )
        for item in signals
        if after <= item.record.day < before
        and item.record.arrived <= reference_day
        and item.record.case_id in labels
    ]


def backcheck(signals, intake, bounds, model):
    calibration = paired(
        signals,
        intake,
        bounds.train_before,
        bounds.calibrate_before,
        bounds.calibrate_before - 1,
        model,
    )
    holdout = paired(
        signals,
        intake,
        bounds.calibrate_before,
        bounds.validate_before,
        bounds.snapshot - 1,
        model,
    )
    steps = calibrate(calibration, model.incumbent)
    evidence = [
        replace(row, predicted=apply_calibration(row.predicted, steps))
        for row in holdout
    ]
    radius = (
        None
        if TARGET in {"binary", "anomaly"} or len(calibration) < 16
        else percentile(
            [abs(row.actual - row.predicted) for row in calibration if row.occurred],
            0.80,
        )
    )
    overall = evaluate(evidence, radius)
    loss, benchmark = overall["loss"], overall["reference_loss"]
    if TARGET == "anomaly":
        rank = overall["auc"]
        passed = rank is not None and rank >= 0.48
    else:
        passed = (
            loss is not None
            and benchmark is not None
            and loss <= 1.25 * benchmark + 0.05
        )
    grouped = defaultdict(list)
    for row in evidence:
        grouped[row.group].append(row)
    report = {
        "metric": METRIC_LABEL,
        "overall": overall,
        "groups": {k: evaluate(rows, radius) for k, rows in sorted(grouped.items())},
        "calibration_cases": len(calibration),
        "holdout_cases": len(holdout),
        "holdout_days": [bounds.calibrate_before, bounds.validate_before - 1],
        "label_cutoffs": [
            bounds.train_before - 1,
            bounds.calibrate_before - 1,
            bounds.snapshot - 1,
        ],
        "fold_start": [
            bounds.train_before,
            bounds.calibrate_before,
            bounds.validate_before,
        ],
        "calibration_points": len(steps),
        "interval_radius": radius,
    }
    gate = (
        passed
        and model.state is not None
        and len(calibration) >= 16
        and overall["observed_support"] >= 16
    )
    return Assessment(steps, radius, gate, report)


def replay_receipts(signals, intake, bounds, model):
    """独立回放段的占盘回执，截止日为快照前一日。

    截止日之后才确认的回执不进入当班上界；线上试算与离线回放共用
    occupancy_bounds 中的同一估计函数，保证上界一致。
    """
    holdout = paired(
        signals,
        intake,
        bounds.calibrate_before,
        bounds.validate_before,
        bounds.snapshot - 1,
        model,
    )
    return build_receipts(holdout, bounds.snapshot - 1)


def score_card(model, assessment, signal):
    estimate = apply_calibration(score(model, signal), assessment.calibration)
    prior = score(model, signal, baseline=True)
    lower = (
        max(0.0, estimate - assessment.radius)
        if assessment.radius is not None
        else None
    )
    upper = estimate + assessment.radius if assessment.radius is not None else None
    return ScoreCard(signal, estimate, prior, lower, upper)
