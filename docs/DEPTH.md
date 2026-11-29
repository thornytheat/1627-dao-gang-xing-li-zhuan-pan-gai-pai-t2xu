# 模块与边界验证

所属领域 AI/ML，子方向 传统ML。

## 功能模块

| 序号 | 模块 | 职责 | 实现 | 测试 |
| --- | --- | --- | --- | --- |
| M1 | arrival_manifests | 单据接入与时点裁决 | `src/beltwindow/arrival_manifests/service.py` | `tests/test_arrival_manifests.py` |
| M2 | unload_factors | 业务特征与时点档案 | `src/beltwindow/unload_factors/service.py` | `tests/test_unload_factors.py` |
| M3 | belt_stump_ensemble | 训练、估计与基线 | `src/beltwindow/belt_stump_ensemble/service.py` | `tests/test_belt_stump_ensemble.py` |
| M4 | connection_backtest | 时间回放与核验 | `src/beltwindow/connection_backtest/service.py` | `tests/test_connection_backtest.py` |
| M5 | terminal_shift | 群组偏移与可信分派 | `src/beltwindow/terminal_shift/service.py` | `tests/test_terminal_shift.py` |
| M6 | carousel_windows | 业务锁与资源分派 | `src/beltwindow/carousel_windows/service.py` | `tests/test_carousel_windows.py` |
| M7 | bag_handoff | 逐单证据与资源守恒 | `src/beltwindow/bag_handoff/service.py` | `tests/test_bag_handoff.py` |
| M8 | board_sequence | 版本登记与追溯 | `src/beltwindow/board_sequence/service.py` | `tests/test_board_sequence.py` |
| M9 | occupancy_bounds | 占盘上界收缩估计与回放超时治理 | `src/beltwindow/occupancy_bounds/service.py` | `tests/test_occupancy_bounds.py`、`tests/test_occupancy_allocation.py` |

## 易错边界

| 用例 | 业务后果 | 处理位置 | 验证位置 |
| --- | --- | --- | --- |
| TRAP-14 | 同版本异值隔离，较旧修订不能复活 | `src/beltwindow/arrival_manifests/service.py` | `tests/test_arrival_manifests.py::test_conflicting_revision_is_quarantined` |
| TRAP-19 | 业务锁优先，未获准的单据不消耗资源 | `src/beltwindow/carousel_windows/service.py` | `tests/test_carousel_windows.py::test_prohibited_entries_never_spend` |
| TRAP-26 | 使用过期版本登记被拒，保留前次结果 | `src/beltwindow/board_sequence/service.py` | `tests/test_board_sequence.py::test_stale_generation_keeps_prior` |
| TRAP-32 | 零方差业务特征仍有有界尺度 | `src/beltwindow/unload_factors/service.py` | `tests/test_unload_factors.py::test_zero_variance_uses_unit_scale` |
| TRAP-42 | 训练冻结后到达的单据或回执不会回填 | `src/beltwindow/unload_factors/service.py` | `tests/test_unload_factors.py::test_future_and_late_measurements_do_not_fit` |
| TRAP-43 | 训练与独立回放的单据按时段隔离 | `src/beltwindow/connection_backtest/service.py` | `tests/test_connection_backtest.py::test_holdout_separates_ordered_periods` |
| TRAP-44 | 稀疏或常量参考出现越界值时拦住自动分派 | `src/beltwindow/terminal_shift/service.py` | `tests/test_terminal_shift.py::test_constant_distribution_detects_outside` |
| TRAP-53 | 同批重排仍得到相同证据和决策 | `src/beltwindow/bag_handoff/service.py` | `tests/test_bag_handoff.py::test_report_is_permutation_invariant` |
| TRAP-54 | 单笔推理与合并调用的结果一致 | `src/beltwindow/belt_stump_ensemble/service.py` | `tests/test_belt_stump_ensemble.py::test_score_is_batch_invariant` |
| TRAP-61 | 回放截止后晚到的回执不进入当班上界 | `src/beltwindow/occupancy_bounds/service.py` | `tests/test_occupancy_bounds.py::test_late_receipts_after_cutoff_never_enter_bound` |
| TRAP-62 | 未卸完且仍在上界内按未定，不进超时率分母 | `src/beltwindow/occupancy_bounds/service.py` | `tests/test_occupancy_bounds.py::test_pending_receipts_excluded_from_overdue_denominator` |
| TRAP-63 | 小样本组借全场证据但不照搬全场上界 | `src/beltwindow/occupancy_bounds/service.py` | `tests/test_occupancy_bounds.py::test_small_sample_borrows_global_evidence` |
| TRAP-64 | 可判定不足或超时率超两成转人工、不占额度 | `src/beltwindow/occupancy_bounds/service.py`、`src/beltwindow/carousel_windows/domain.py` | `tests/test_occupancy_allocation.py::test_manual_review_group_never_reserves_quota` |
| TRAP-65 | 备盘窗口放不下上界整格不占额度，广播航班照常锁定 | `src/beltwindow/carousel_windows/domain.py` | `tests/test_occupancy_allocation.py::test_window_shorter_than_whole_cells_spends_no_quota` |
| TRAP-66 | 离线回放与线上试算对同一组上界一致 | `src/beltwindow/occupancy_bounds/service.py` | `tests/test_occupancy_bounds.py::test_book_is_deterministic_across_calls` |
