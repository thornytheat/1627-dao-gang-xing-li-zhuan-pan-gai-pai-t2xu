from types import SimpleNamespace

from beltwindow.carousel_windows.contracts import Allocation
from beltwindow.carousel_windows.domain import project_request
from beltwindow.carousel_windows.service import allocate, allocate_requests
from beltwindow.occupancy_bounds.contracts import OccupancyReceipt
from beltwindow.occupancy_bounds.service import bound_book, build_receipts

G1, G2 = "东翼国内", "西翼国内"
GROUPS = (G1, G2)


def make_receipts():
    rows = []
    for i in range(28):
        rows.append(
            OccupancyReceipt(f"a{i}", G1, day=100, duration=30 + i % 6, finished=True)
        )
    for i in range(28):
        rows.append(
            OccupancyReceipt(f"b{i}", G2, day=100, duration=28 + i % 5, finished=True)
        )
    return rows


def make_book():
    return bound_book(make_receipts(), groups=GROUPS)


def make_signal(case_id, group, *, free_slot, announced=0, minutes=40, clock=40):
    record = SimpleNamespace(
        case_id=case_id,
        group=group,
        day=120,
        clock=clock,
        reported={
            "bags": 120.0,
            "transfer": 20.0,
            "loaders": 4.0,
            "minutes": float(minutes),
            "walk": 10.0,
            "free_slot": float(free_slot),
            "announced": float(announced),
        },
    )
    return SimpleNamespace(record=record)


def make_card(signal, estimate=60.0):
    return SimpleNamespace(
        signal=signal, estimate=estimate, prior=55.0, lower=40.0, upper=75.0
    )


def allowed_gate():
    return SimpleNamespace(allowed=True, reasons=(), source="trained")


def test_units_derive_from_group_bound_not_point_estimate():
    book = make_book()
    signal = make_signal("C1", G1, free_slot=90)
    request = project_request(make_card(signal), allowed_gate(), 121, book)
    expected_units = book.groups[G1].bound_minutes // 15 + 1
    assert request.occupancy_bound == book.groups[G1].bound_minutes
    assert request.units == expected_units
    assert request.status == "candidate"


def test_window_shorter_than_whole_cells_spends_no_quota():
    book = make_book()
    bound = book.groups[G1].bound_minutes
    units = bound // 15 + 1
    # 窗口比整格少一分钟：放不下，搁置且不进候选。
    signal = make_signal("C2", G1, free_slot=units * 15 - 1)
    request = project_request(make_card(signal), allowed_gate(), 121, book)
    assert request.status == "held"
    assert request.reason == "WINDOW_TOO_SHORT"
    allocation = allocate_requests([request], 50)
    assert allocation.used == 0


def test_announced_flight_stays_locked_even_with_capacity():
    book = make_book()
    signal = make_signal("C3", G1, free_slot=90, announced=1)
    request = project_request(make_card(signal), allowed_gate(), 121, book)
    assert request.status == "held" and request.reason == "BUSINESS_LOCK"
    allocation = allocate_requests([request], 50)
    assert allocation.used == 0
    assert allocation.decisions[0].status == "held"


def test_manual_review_group_never_reserves_quota():
    # G2 只给 2 条已完成回执，触发可判定不足转人工。
    thin = [
        OccupancyReceipt("t1", G2, day=100, duration=30, finished=True),
        OccupancyReceipt("t2", G2, day=100, duration=31, finished=True),
    ]
    book = bound_book(make_receipts()[:28] + thin, groups=GROUPS)
    assert book.groups[G2].manual_review
    signal = make_signal("C4", G2, free_slot=90)
    request = project_request(make_card(signal), allowed_gate(), 121, book)
    assert request.status == "manual"
    assert request.reason == "OCCUPANCY_REPLAY_REVIEW"
    assert allocate_requests([request], 50).used == 0


def test_tighter_connection_wins_quota_first():
    # 直接构造同优先级、同格数、不同资源的候选，验证排序键让联程余量紧的
    # 航班先占额度（总额度只够一单时，紧的不被挤掉）。
    from beltwindow.carousel_windows.contracts import Request

    def request(case_id, resource, slack):
        return Request(
            case_id=case_id,
            cohort=resource,
            calendar_day=121,
            tick=40,
            resource=resource,
            units=1,
            estimate=60.0,
            low=None,
            high=None,
            priority=10.0,
            source="trained",
            status="candidate",
            reason="RULE_ELIGIBLE",
            details=(),
            next_step="生成转盘改派预案",
            occupancy_bound=15,
            slack_minutes=float(slack),
        )

    tight = request("TIGHT", G1, 14)
    loose = request("LOOSE", G2, 80)
    # 容量 1 只放得下一单；各 1 格不触资源上限（容量//2=0 时 max(1,...)=1），
    # 排序键让联程余量更紧的 TIGHT 先占额度。
    allocation = allocate_requests([loose, tight], 1)
    issued = [r.case_id for r in allocation.decisions if r.status == "allocated"]
    assert issued == ["TIGHT"]
    deferred = next(r for r in allocation.decisions if r.status == "deferred")
    assert deferred.case_id == "LOOSE"
    by_id = {r.case_id: r for r in allocation.decisions}
    assert by_id["LOOSE"].slack_minutes == 80.0
    assert by_id["TIGHT"].slack_minutes == 14.0


def test_replay_cutoff_excludes_late_receipts_from_bound():
    class Row:
        def __init__(self, case_id, group, actual, occurred, available, day):
            self.case_id = case_id
            self.group = group
            self.actual = actual
            self.occurred = occurred
            self.available = available
            self.day = day

    bounds = SimpleNamespace(
        calibrate_before=90, validate_before=120, snapshot=121
    )
    rows = [
        Row("ok", G1, 32, True, 110, 100),
        Row("late", G1, 180, True, 121, 100),  # 与快照同日到达，超过截止日
    ]
    # replay_receipts 的截止语义直接由 build_receipts 承担，这里验证该语义。
    picked = build_receipts(rows, cutoff_day=120)
    assert [r.case_id for r in picked] == ["ok"]


def test_offline_and_online_use_identical_bound_for_same_group():
    # 同一批回执，无论调用顺序如何，bound_book 给出相同上界；线上试算与
    # 离线回放都经由该函数，避免两套口径。
    receipts = make_receipts()
    offline = bound_book(receipts, groups=GROUPS)
    online = bound_book(list(reversed(receipts)), groups=GROUPS)
    assert offline.groups[G1].bound_minutes == online.groups[G1].bound_minutes
    assert offline == online


def test_allocate_signature_accepts_bound_book_end_to_end():
    book = make_book()
    pairs = [
        (make_card(make_signal("A", G1, free_slot=90)), allowed_gate()),
        (make_card(make_signal("B", G2, free_slot=90)), allowed_gate()),
    ]
    result = allocate(pairs, 20, snapshot=120, bound_book=book)
    assert isinstance(result, Allocation)
    assert result.used == sum(r.units for r in result.decisions if r.status == "allocated")
