from math import fsum
from statistics import mean


MIN_TERM = 10


def _fit_gate(order_by_axis, residuals):
    energy = fsum(value**2 for value in residuals)
    total = fsum(residuals)
    winner = None
    for axis, readings in enumerate(order_by_axis):
        score_prefix = 0.0
        for count, (position, row_index) in enumerate(readings[:-1], 1):
            score_prefix += residuals[row_index]
            rest = len(readings) - count
            next_position = readings[count][0]
            if count < MIN_TERM or rest < MIN_TERM or next_position <= position:
                continue
            left = score_prefix / count
            right = (total - score_prefix) / rest
            residual_energy = energy - count * left**2 - rest * right**2
            node = (residual_energy, axis, (position + next_position) / 2, left, right)
            if winner is None or node < winner:
                winner = node
    return winner


def train(rows):
    labels = [row.y for row in rows]
    prior = mean(labels)
    fitted = [prior] * len(rows)
    order_by_axis = [
        sorted((row.raw[axis], ix) for ix, row in enumerate(rows))
        for axis in range(len(rows[0].raw))
    ]
    gates = []
    for _ in range(28):
        residuals = [sample - y for sample, y in zip(labels, fitted)]
        gate = _fit_gate(order_by_axis, residuals)
        if gate is None or fsum(r * r for r in residuals) - gate[0] < 0.06:
            break
        _, axis, cut, lower, upper = gate
        scale = 0.22
        gates.append((axis, cut, lower * scale, upper * scale))
        for ix, row in enumerate(rows):
            fitted[ix] += scale * (lower if row.raw[axis] <= cut else upper)
    return {
        "base_minutes": prior,
        "gates": gates,
        "training_mae": mean(abs(a - b) for a, b in zip(labels, fitted)),
    }


def infer(state, signal):
    return state["base_minutes"] + fsum(
        left if signal.vector[key] <= cut else right
        for key, cut, left, right in state["gates"]
    )


def explain(state):
    counts = {}
    for axis, _, _, _ in state["gates"]:
        counts[str(axis)] = counts.get(str(axis), 0) + 1
    return {
        "trees": len(state["gates"]),
        "split_use": counts,
        "unload_mae_min": state["training_mae"],
        "learning_rate": 0.22,
    }
