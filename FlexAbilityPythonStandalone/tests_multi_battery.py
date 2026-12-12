from aggregation import FlexibilityAggregator, ProportionalDisaggregator
from fleet_model import BatteryFleet


BATTERIES = [
    {
        "id": "B1",
        "capacity_kwh": 100,
        "soc_init": 0.50,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_max_kw": 30,
    },
    {
        "id": "B2",
        "capacity_kwh": 60,
        "soc_init": 0.80,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_max_kw": 20,
    },
    {
        "id": "B3",
        "capacity_kwh": 120,
        "soc_init": 0.35,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_max_kw": 40,
    },
]


def test_initial_individual_flexibility():
    fleet = BatteryFleet(BATTERIES)
    flex = fleet.get_individual_flexibility(1)

    assert flex["B1"]["p_min_kw"] == -30
    assert flex["B1"]["p_max_kw"] == 30

    assert round(flex["B2"]["p_min_kw"], 6) == -20
    assert round(flex["B2"]["p_max_kw"], 6) == 6

    assert round(flex["B3"]["p_min_kw"], 6) == -18
    assert round(flex["B3"]["p_max_kw"], 6) == 40


def test_initial_aggregate_flexibility():
    fleet = BatteryFleet(BATTERIES)
    p_min, p_max = fleet.get_aggregate_flexibility(1)

    assert round(p_min, 6) == -68
    assert round(p_max, 6) == 76


def test_positive_disaggregation_sums_to_request():
    fleet = BatteryFleet(BATTERIES)
    result = fleet.dispatch_aggregate_request(60, 1)

    total = sum(result["individual_setpoints"].values())
    assert round(total, 6) == 60
    assert result["clipped"] is False


def test_negative_disaggregation_sums_to_request():
    fleet = BatteryFleet(BATTERIES)
    result = fleet.dispatch_aggregate_request(-50, 1)

    total = sum(result["individual_setpoints"].values())
    assert round(total, 6) == -50
    assert result["clipped"] is False


def test_positive_request_is_clipped_at_aggregate_limit():
    fleet = BatteryFleet(BATTERIES)
    result = fleet.dispatch_aggregate_request(100, 1)

    assert round(result["aggregate_p_max_kw"], 6) == 76
    assert round(result["aggregate_setpoint_kw"], 6) == 76
    assert result["clipped"] is True


def test_negative_request_is_clipped_at_aggregate_limit():
    fleet = BatteryFleet(BATTERIES)
    result = fleet.dispatch_aggregate_request(-100, 1)

    assert round(result["aggregate_p_min_kw"], 6) == -68
    assert round(result["aggregate_setpoint_kw"], 6) == -68
    assert result["clipped"] is True


def test_individual_setpoints_stay_inside_flexibility():
    fleet = BatteryFleet(BATTERIES)

    for request in (60, -50, 100, -100):
        result = fleet.dispatch_aggregate_request(request, 1)

        for battery_id, setpoint in result["individual_setpoints"].items():
            flex = result["individual_flexibility"][battery_id]
            assert setpoint >= flex["p_min_kw"] - 1e-9
            assert setpoint <= flex["p_max_kw"] + 1e-9


def test_soc_updates_after_aggregate_dispatch():
    fleet = BatteryFleet(BATTERIES)
    soc_before = fleet.get_soc()

    result = fleet.dispatch_aggregate_request(60, 1)
    fleet.update_soc(result["individual_setpoints"], 1)

    soc_after = fleet.get_soc()

    assert soc_after["B1"] > soc_before["B1"]
    assert soc_after["B2"] > soc_before["B2"]
    assert soc_after["B3"] > soc_before["B3"]


def test_zero_request_gives_zero_setpoints():
    fleet = BatteryFleet(BATTERIES)
    result = fleet.dispatch_aggregate_request(0, 1)

    assert result["aggregate_setpoint_kw"] == 0
    assert all(
        abs(value) < 1e-12
        for value in result["individual_setpoints"].values()
    )


def test_aggregate_flexibility_changes_with_soc():
    fleet = BatteryFleet(BATTERIES)
    before = fleet.get_aggregate_flexibility(1)

    result = fleet.dispatch_aggregate_request(60, 1)
    fleet.update_soc(result["individual_setpoints"], 1)

    after = fleet.get_aggregate_flexibility(1)

    assert after != before
    assert after[1] < before[1]


def test_duplicate_battery_ids_raise_error():
    invalid_specs = [BATTERIES[0], dict(BATTERIES[0])]

    try:
        BatteryFleet(invalid_specs)
    except ValueError:
        return

    raise AssertionError("Expected ValueError for duplicate battery IDs")


def test_empty_aggregation_raises_error():
    try:
        FlexibilityAggregator.aggregate({})
    except ValueError:
        return

    raise AssertionError("Expected ValueError for empty flexibility input")


def run_all_tests():
    tests = [
        test_initial_individual_flexibility,
        test_initial_aggregate_flexibility,
        test_positive_disaggregation_sums_to_request,
        test_negative_disaggregation_sums_to_request,
        test_positive_request_is_clipped_at_aggregate_limit,
        test_negative_request_is_clipped_at_aggregate_limit,
        test_individual_setpoints_stay_inside_flexibility,
        test_soc_updates_after_aggregate_dispatch,
        test_zero_request_gives_zero_setpoints,
        test_aggregate_flexibility_changes_with_soc,
        test_duplicate_battery_ids_raise_error,
        test_empty_aggregation_raises_error,
    ]

    for test in tests:
        test()
        print(f"PASS: {test.__name__}")

    print(f"\nAll {len(tests)} multi-battery tests passed.")


if __name__ == "__main__":
    run_all_tests()
