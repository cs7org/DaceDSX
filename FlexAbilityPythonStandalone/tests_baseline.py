from baseline_flexibility import calculate_relative_flexibility


def test_baseline_zero():
    p_base, d_min, d_max = calculate_relative_flexibility(-30, 30, 0)
    assert p_base == 0
    assert d_min == -30
    assert d_max == 30


def test_nonzero_baseline():
    p_base, d_min, d_max = calculate_relative_flexibility(-30, 30, 10)
    assert p_base == 10
    assert d_min == -40
    assert d_max == 20


def test_infeasible_baseline_rejected():
    try:
        calculate_relative_flexibility(-5, 10, 20)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


if __name__ == "__main__":
    tests = [
        test_baseline_zero,
        test_nonzero_baseline,
        test_infeasible_baseline_rejected,
    ]
    for test in tests:
        test()
        print(f"PASS: {test.__name__}")
    print(f"\nAll {len(tests)} baseline tests passed.")
