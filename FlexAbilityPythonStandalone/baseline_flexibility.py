"""
First step beyond UC-BESS-01:
express absolute feasible power as deviations around a reference/baseline power.

This module deliberately does NOT yet add aggregation, optimization or DaceDSX.
"""


def calculate_relative_flexibility(p_min_kw, p_max_kw, baseline_kw):
    """
    Convert an absolute feasible interval [P_min, P_max] into the feasible
    deviation interval around a baseline P_base.

        Delta P_min = P_min - P_base
        Delta P_max = P_max - P_base

    With this project's sign convention:
        Delta P > 0 -> more charging / more grid import than baseline
        Delta P < 0 -> less charging or more discharging than baseline
    """
    p_min_kw = float(p_min_kw)
    p_max_kw = float(p_max_kw)
    baseline_kw = float(baseline_kw)

    if p_min_kw > p_max_kw:
        raise ValueError("Require p_min_kw <= p_max_kw")

    if baseline_kw < p_min_kw or baseline_kw > p_max_kw:
        raise ValueError(
            "baseline_kw must lie inside the current feasible absolute power interval"
        )

    return baseline_kw, p_min_kw - baseline_kw, p_max_kw - baseline_kw


if __name__ == "__main__":
    p_min, p_max = -30.0, 30.0
    baseline = 10.0

    p_base, delta_min, delta_max = calculate_relative_flexibility(
        p_min, p_max, baseline
    )

    print(f"Absolute feasible power: [{p_min:.1f}, {p_max:.1f}] kW")
    print(f"Baseline power: {p_base:.1f} kW")
    print(
        f"Feasible deviation around baseline: "
        f"[{delta_min:.1f}, {delta_max:.1f}] kW"
    )
