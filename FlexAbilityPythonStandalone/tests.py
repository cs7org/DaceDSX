from battery_usecase import Battery, validate_simulation_settings


def close(a, b, tol=1e-9):
    assert abs(a - b) <= tol, f"{a} != {b}"


def test_initial_flexibility():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    p_min, p_max = b.calculate_flexibility(1)
    close(p_min, -30)
    close(p_max, 30)


def test_energy_limited_charging():
    b = Battery(100, 0.85, 0.20, 0.90, 30)
    _, p_max = b.calculate_flexibility(1)
    close(p_max, 5)


def test_energy_limited_discharging():
    b = Battery(100, 0.25, 0.20, 0.90, 30)
    p_min, _ = b.calculate_flexibility(1)
    close(p_min, -5)


def test_request_clipping_charging():
    b = Battery(100, 0.85, 0.20, 0.90, 30)
    setpoint, _, p_max = b.dispatch(30, 1)
    close(p_max, 5)
    close(setpoint, 5)


def test_request_clipping_discharging():
    b = Battery(100, 0.25, 0.20, 0.90, 30)
    setpoint, p_min, _ = b.dispatch(-30, 1)
    close(p_min, -5)
    close(setpoint, -5)


def test_soc_update_charging():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    clipped = b.update_soc(20, 1)
    close(b.soc, 0.70)
    assert clipped is False


def test_soc_update_discharging():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    clipped = b.update_soc(-20, 1)
    close(b.soc, 0.30)
    assert clipped is False


def test_soc_safety_guard_visible():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    clipped = b.update_soc(100, 1)
    close(b.soc, 0.90)
    assert clipped is True


def test_zero_charge_at_soc_max():
    b = Battery(100, 0.90, 0.20, 0.90, 30)
    _, p_max = b.calculate_flexibility(1)
    close(p_max, 0)


def test_zero_discharge_at_soc_min():
    b = Battery(100, 0.20, 0.20, 0.90, 30)
    p_min, _ = b.calculate_flexibility(1)
    close(p_min, 0)


def test_horizon_changes_energy_limited_power():
    b = Battery(100, 0.80, 0.20, 0.90, 30)
    _, p_max_1h = b.calculate_flexibility(1)
    _, p_max_2h = b.calculate_flexibility(2)
    close(p_max_1h, 10)
    close(p_max_2h, 5)


def test_invalid_horizon():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    try:
        b.calculate_flexibility(0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_invalid_time_step():
    b = Battery(100, 0.50, 0.20, 0.90, 30)
    try:
        b.update_soc(10, 0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_time_step_must_not_exceed_horizon():
    scfg = {
        "flexibility_horizon_h": 1.0,
        "time_step_h": 2.0,
        "requests_kw": [10.0],
    }
    try:
        validate_simulation_settings(scfg)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def run_all_tests():
    tests = [
        test_initial_flexibility,
        test_energy_limited_charging,
        test_energy_limited_discharging,
        test_request_clipping_charging,
        test_request_clipping_discharging,
        test_soc_update_charging,
        test_soc_update_discharging,
        test_soc_safety_guard_visible,
        test_zero_charge_at_soc_max,
        test_zero_discharge_at_soc_min,
        test_horizon_changes_energy_limited_power,
        test_invalid_horizon,
        test_invalid_time_step,
        test_time_step_must_not_exceed_horizon,
    ]
    for test in tests:
        test()
        print(f"PASS: {test.__name__}")
    print(f"\nAll {len(tests)} tests passed.")


if __name__ == "__main__":
    run_all_tests()
