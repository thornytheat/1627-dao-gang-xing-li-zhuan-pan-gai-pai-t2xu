import pytest

from beltwindow.occupancy_bounds.contracts import (
    BoundBook,
    OccupancyReceipt,
    ReplayVerdict,
)
from beltwindow.occupancy_bounds.service import (
    MIN_DECIDABLE,
    TIMEOUT_LIMIT,
    bound_book,
    build_receipts,
    estimate_group_bound,
    grid_units,
    judge_receipt,
    percentile,
)

G1, G2, G3 = "东翼国内", "西翼国内", "区域联程"
GROUPS = (G1, G2, G3)


def receipt(case_id, group, duration, *, finished=True, late=False):
    return OccupancyReceipt(
        case_id=case_id,
        group=group,
        day=100,
        duration=float(duration),
        finished=finished,
        arrived_late=late,
    )


def finished_block(group, prefix, values):
    return [
        receipt(f"{prefix}-{i}", group, value, finished=True)
        for i, value in enumerate(values)
    ]


def test_percentile_uses_ceil_rank_convention():
    assert percentile([10, 20, 30, 40, 50], 0.8) == 50
    assert percentile([10, 20], 0.8) == 20
    assert percentile([]) is None


def test_judge_finished_receipt_against_bound():
    bound = 45
    assert judge_receipt(receipt("a", G1, 44), bound) == ReplayVerdict.ON_TIME
    assert judge_receipt(receipt("b", G1, 45), bound) == ReplayVerdict.ON_TIME
    assert judge_receipt(receipt("c", G1, 46), bound) == ReplayVerdict.OVERDUE


def test_unfinished_within_bound_is_pending_not_overdue():
    # 还没卸完、已耗时仍在上界内：按未定处理，不进超时率分母。
    pending = receipt("p", G1, 30, finished=False)
    assert judge_receipt(pending, 45) == ReplayVerdict.PENDING
    # 还没卸完但已耗时超过上界：算超时。
    overdue = receipt("o", G1, 46, finished=False)
    assert judge_receipt(overdue, 45) == ReplayVerdict.OVERDUE


def test_late_receipts_after_cutoff_never_enter_bound():
    class Row:
        def __init__(self, case_id, group, actual, occurred, available, day):
            self.case_id = case_id
            self.group = group
            self.actual = actual
            self.occurred = occurred
            self.available = available
            self.day = day

    rows = [
        Row("on", G1, 30, True, 99, 90),
        Row("late", G1, 95, True, 101, 90),  # 截止日 100 之后才到
    ]
    receipts = build_receipts(rows, cutoff_day=100)
    assert [r.case_id for r in receipts] == ["on"]


def test_arrived_late_flag_excluded_from_book():
    receipts = finished_block(G1, "g1", list(range(20, 40)))
    receipts += [receipt("late-1", G1, 200, late=True)]
    book = bound_book(receipts, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.replay_total == 20  # 晚到回执不影响当班上界
    assert entry.bound_minutes < 100


def test_small_sample_borrows_global_evidence():
    # 大样本对照组锚定全场分位与尺度。
    anchor = finished_block(G2, "anchor", [30 + i % 5 for i in range(60)])
    # 本组只有 2 条且偏短，不能照本组经验给出压不住超时的窄上界。
    thin = finished_block(G1, "thin", [22, 24])
    book = bound_book(anchor + thin, groups=GROUPS)
    global_q = book.global_quantile
    alone = estimate_group_bound(thin, global_q, book.global_scale)
    # 收缩权重显著小于 0.5，主要依赖全场先验。
    assert alone["shrinkage"] < 0.5
    # 借用全场后上界高于本组两条短样本的最大值。
    assert alone["bound_minutes"] > 24
    # 但不会照搬全场 80 分位：上界不超过全场分位加一格。
    assert alone["bound_minutes"] <= global_q + 15


def test_group_without_decidable_replay_goes_manual():
    anchor = finished_block(G2, "anchor", [30 + i % 5 for i in range(60)])
    # G1 只有尚未卸完且都在上界内的未定回执，可判定数为 0。
    pending_only = [
        receipt("u1", G1, 10, finished=False),
        receipt("u2", G1, 12, finished=False),
    ]
    book = bound_book(anchor + pending_only, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.manual_review
    assert entry.decidable == 0 and entry.pending == 2
    assert "NO_FINISHED_REPLAY" in entry.reasons
    assert book.bound_for(G1) is None


def test_few_decidable_replays_go_manual_even_with_finished():
    anchor = finished_block(G2, "anchor", [30 + i % 5 for i in range(60)])
    # 有 3 条已完成（可判定），但低于 MIN_DECIDABLE=5。
    thin = finished_block(G1, "thin", [28, 31, 33])
    book = bound_book(anchor + thin, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.decidable == 3
    assert entry.manual_review
    assert "INSUFFICIENT_DECIDABLE_REPLAY" in entry.reasons


def test_group_with_no_finished_replay_goes_manual():
    anchor = finished_block(G2, "anchor", [30 + i % 5 for i in range(60)])
    book = bound_book(anchor, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.manual_review and "NO_FINISHED_REPLAY" in entry.reasons


def test_overdue_rate_above_twenty_percent_goes_manual():
    # 构造一个上界压不住的组：先给足全场锚点，再让 G1 长尾占比超过两成。
    anchor = finished_block(G2, "anchor", [30 + i % 4 for i in range(80)])
    values = [30] * 16 + [120] * 8  # 24 条里 8 条长尾，超时率 1/3
    heavy = finished_block(G1, "heavy", values)
    book = bound_book(anchor + heavy, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.overdue_rate == pytest.approx(1 / 3)
    assert entry.overdue_rate > TIMEOUT_LIMIT
    assert entry.manual_review and "REPLAY_OVERDUE_RATE" in entry.reasons


def test_pending_receipts_excluded_from_overdue_denominator():
    anchor = finished_block(G2, "anchor", [30 + i % 4 for i in range(80)])
    rows = finished_block(G1, "g1", [30, 31, 32, 33, 34])
    rows += [receipt("pend", G1, 5, finished=False)]  # 未定，不计分母
    book = bound_book(anchor + rows, groups=GROUPS)
    entry = book.groups[G1]
    assert entry.pending == 1
    assert entry.decidable == 5
    assert entry.replay_total == 6


def test_grid_units_round_up_to_whole_cells():
    assert grid_units(46, 15) == 4
    assert grid_units(45, 15) == 3
    assert grid_units(1, 15) == 1
    assert grid_units(None) == 0


def test_book_is_deterministic_across_calls():
    # 离线回放与线上试算对同一批回执必须得到同一个上界。
    receipts = finished_block(G1, "a", range(20, 50)) + finished_block(
        G2, "b", range(25, 55)
    )
    first = bound_book(receipts, groups=GROUPS)
    second = bound_book(list(reversed(receipts)), groups=GROUPS)
    assert first == second
    assert isinstance(first, BoundBook)


def test_min_decidable_threshold_constant():
    assert MIN_DECIDABLE == 5
