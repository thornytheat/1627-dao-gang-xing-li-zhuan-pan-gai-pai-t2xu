PROJECT_NAME = "到港行李转盘改派"
ROLE = "行李服务值班长"
MODEL_LABEL = "残差提升树桩"
TARGET = "continuous"
UNIT = "min"
ACTION_LABEL = "生成转盘改派预案"
RESERVE_LABEL = "备用转盘时窗"
DEFAULT_DAY = 144
DEFAULT_BUDGET = 18
REPORT_LAG = 1
GROUPS = ("东翼国内", "西翼国内", "区域联程", "隔离到港")
SIGNAL_NAMES = ("crew_density", "handoff_pressure", "bus_distance", "unload_size")
WATCH_FEATURE = "crew_density"
METRIC_LABEL = "平均绝对误差"
FIELD_LABELS = {
    "bags": "待卸行李件数",
    "transfer": "联程行李件数",
    "loaders": "有资格的下货组",
    "minutes": "最紧联程余量 min",
    "walk": "摆渡通行 min",
    "free_slot": "备选盘可用 min",
    "announced": "转盘已广播",
}
FIELD_BOUNDS = {
    "bags": (12, 310),
    "transfer": (0, 64),
    "loaders": (1, 9),
    "minutes": (12, 85),
    "walk": (4, 26),
    "free_slot": (10, 90),
    "announced": (0, 1),
}
CRITICAL_FIELDS = frozenset(("announced", "bags", "free_slot"))
