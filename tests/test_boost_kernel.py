from beltwindow.belt_stump_ensemble.estimator import _fit_gate


def test_threshold_refits_discharge_minutes_on_both_sides():
    ranked = [[(i, i) for i in range(28)]]
    residual = [-4] * 14 + [4] * 14
    assert _fit_gate(ranked, residual) == (0.0, 0, 13.5, -4.0, 4.0)
    assert _fit_gate([ranked[0][:10]], residual[:10]) is None
