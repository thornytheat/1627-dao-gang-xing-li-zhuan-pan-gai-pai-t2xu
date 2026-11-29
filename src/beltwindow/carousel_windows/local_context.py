from collections import defaultdict


def _congestion(records, clock):
    blocks = defaultdict(lambda: [0, 0])
    for row in records:
        readings = row.record.reported
        if (
            readings["loaders"] is None
            or readings["bags"] is None
            or readings["announced"] != 1
        ):
            continue
        if abs(row.record.clock - clock) > 6:
            continue
        bucket = row.record.clock // 4
        blocks[bucket][0] += readings["bags"]
        blocks[bucket][1] += readings["loaders"]
    return {hour: total / max(1, workers) for hour, (total, workers) in blocks.items()}


def context(current, neighbors, old, score):
    arrival = current.record.reported
    active = [
        entry for entry in neighbors if abs(entry.record.day - current.record.day) <= 2
    ]
    overlaps = _congestion(active, current.record.clock)
    known = _congestion(old, current.record.clock)
    reference_load = max(known.values(), default=0)
    current_load = max(overlaps.values(), default=0)
    planned_walk = (arrival["walk"] or 0) + min(15, current_load / 40)
    remaining = (arrival["minutes"] or 0) - planned_walk
    blocked = overlaps and remaining < 18 and (arrival["transfer"] or 0) > 33
    return {
        "decision": "联程行李交接需现场领班复核" if blocked else "",
        "support": len(overlaps),
        "transfer_min_after_walk": max(0, remaining),
        "incumbent_cases_per_loader": reference_load,
        "announced_baggage_per_loader": current_load,
        "estimated_belt_use": score,
    }
