# 服务接口

`GET /api/plan?capacity=18` 返回默认快照下的完整方案。`POST /api/plan` 支持提交本地记录，`packet` 内仅含 `observations` 和 `outcomes` 列表。

`GET /api/summary` 返回简读版。`GET /api/decisions/<case_id>` 回读对应测量与标准化特征。`GET /api/compare?capacity=18&against=0` 显示两档额度的逐单状态变更。

以下模块证据可通过 `/api/modules/` 下的相同名称访问。

- `arrival_manifests`
- `unload_factors`
- `belt_stump_ensemble`
- `connection_backtest`
- `terminal_shift`
- `carousel_windows`

各组占盘上界、收缩权重、回放超时率与转人工原因在 `/api/plan` 返回的 `signal_ranges.occupancy_bounds`，逐单留位上界与联程余量见 `decisions[].occupancy_bound`、`decisions[].slack_minutes`，并随 `/api/decisions.csv` 导出。

`GET /api/decisions.csv` 导出本次候选。`POST /api/releases` 接受规划请求的原参数及 `expected_generation`、`run_id`。重试同一个运行标识返回原版本，试图用过期版本登记其他方案返回 409。
