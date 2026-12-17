from all_der_fleet import AllDERFleet
from der_factory import create_der
from heat_pump_der import HeatPumpDER
from household_load_der import HouseholdLoadDER
from interval_disaggregation import IntervalProportionalDisaggregator
from pv_der import PhotovoltaicDER


def test_pv_full_curtailment_range():
    pv = PhotovoltaicDER("PV", [20], 1.0)
    assert pv.calculate_flexibility(1, 0) == (-20, 0.0)


def test_pv_partial_curtailment_range():
    pv = PhotovoltaicDER("PV", [20], 0.25)
    assert pv.calculate_flexibility(1, 0) == (-20, -15)


def test_household_flexibility_range():
    load = HouseholdLoadDER("H", [5], 0.20, 0.10)
    p_min, p_max = load.calculate_flexibility(1, 0)
    assert round(p_min, 6) == 4
    assert round(p_max, 6) == 5.5


def test_heat_pump_range_and_rated_limit():
    hp = HeatPumpDER("HP", [8], 10, 1.0, 0.50)
    p_min, p_max = hp.calculate_flexibility(1, 0)
    assert p_min == 0
    assert p_max == 10


def test_factory_supports_three_new_types():
    pv = create_der({
        "id": "PV", "type": "pv",
        "available_power_profile_kw": [10],
    })
    load = create_der({
        "id": "H", "type": "household_load",
        "base_load_profile_kw": [4],
    })
    hp = create_der({
        "id": "HP", "type": "heat_pump",
        "baseline_power_profile_kw": [3],
        "rated_power_kw": 5,
    })

    assert pv.get_state(0)["der_type"] == "pv"
    assert load.get_state(0)["der_type"] == "household_load"
    assert hp.get_state(0)["der_type"] == "heat_pump"


def test_interval_disaggregation_supports_nonzero_centered_intervals():
    flex = {
        "PV": {"p_min_kw": -20, "p_max_kw": 0},
        "LOAD": {"p_min_kw": 4, "p_max_kw": 6},
    }

    target, p_min, p_max, setpoints = (
        IntervalProportionalDisaggregator.disaggregate(
            request_kw=-5,
            individual_flexibility=flex,
        )
    )

    assert p_min == -16
    assert p_max == 6
    assert round(sum(setpoints.values()), 6) == round(target, 6)
    assert setpoints["PV"] >= -20
    assert setpoints["PV"] <= 0
    assert setpoints["LOAD"] >= 4
    assert setpoints["LOAD"] <= 6


def test_interval_disaggregation_clips_aggregate_request():
    flex = {
        "A": {"p_min_kw": 2, "p_max_kw": 4},
        "B": {"p_min_kw": -1, "p_max_kw": 3},
    }

    target, p_min, p_max, _ = (
        IntervalProportionalDisaggregator.disaggregate(
            request_kw=20,
            individual_flexibility=flex,
        )
    )

    assert p_min == 1
    assert p_max == 7
    assert target == 7


def test_all_five_der_types_can_share_one_fleet():
    fleet = AllDERFleet([
        {
            "id": "B1",
            "type": "stationary_battery",
            "capacity_kwh": 100,
            "soc_init": 0.5,
            "soc_min": 0.2,
            "soc_max": 0.9,
            "p_max_kw": 30,
        },
        {
            "id": "EV1",
            "type": "ev",
            "capacity_kwh": 60,
            "soc_init": 0.5,
            "soc_min": 0.2,
            "soc_max": 0.9,
            "p_charge_max_kw": 11,
            "p_discharge_max_kw": 11,
            "availability_windows": [{"start_step": 0, "end_step": 2}],
            "v2g_enabled": True,
        },
        {
            "id": "PV1",
            "type": "pv",
            "available_power_profile_kw": [20, 20],
        },
        {
            "id": "H1",
            "type": "household_load",
            "base_load_profile_kw": [4, 4],
        },
        {
            "id": "HP1",
            "type": "heat_pump",
            "baseline_power_profile_kw": [5, 5],
            "rated_power_kw": 8,
        },
    ])

    types = {
        state["der_type"]
        for state in fleet.get_states(0).values()
    }

    assert types == {
        "stationary_battery",
        "ev",
        "pv",
        "household_load",
        "heat_pump",
    }


def test_all_der_setpoints_sum_to_aggregate_setpoint():
    from all_der_usecase import load_config
    fleet = AllDERFleet(load_config()["resources"])

    result = fleet.dispatch_aggregate_request(
        request_kw=20,
        horizon_h=1,
        step=0,
    )

    assert round(
        sum(result["individual_setpoints"].values()), 6
    ) == round(result["aggregate_setpoint_kw"], 6)


def test_all_individual_setpoints_stay_in_bounds():
    from all_der_usecase import load_config
    fleet = AllDERFleet(load_config()["resources"])

    for step, request in enumerate([20, -25, 30, -15, 25, 40]):
        result = fleet.dispatch_aggregate_request(
            request_kw=request,
            horizon_h=1,
            step=step,
        )

        for der_id, setpoint in result["individual_setpoints"].items():
            flex = result["individual_flexibility"][der_id]
            assert setpoint >= flex["p_min_kw"] - 1e-9
            assert setpoint <= flex["p_max_kw"] + 1e-9


def test_pv_profile_changes_aggregate_flexibility():
    from all_der_usecase import load_config
    fleet = AllDERFleet(load_config()["resources"])

    step0 = fleet.get_individual_flexibility(1, 0)
    step2 = fleet.get_individual_flexibility(1, 2)

    assert step0["PV1"]["p_min_kw"] == -20
    assert step2["PV1"]["p_min_kw"] == -40


def test_storage_soc_updates_but_profile_der_need_no_soc():
    from all_der_usecase import load_config
    fleet = AllDERFleet(load_config()["resources"])

    before = fleet.get_states(0)
    result = fleet.dispatch_aggregate_request(20, 1, 0)
    fleet.apply_dispatch(result["individual_setpoints"], 1, 0)
    after = fleet.get_states(0)

    assert "soc" in before["B1"]
    assert "soc" in before["EV1"]
    assert "soc" not in before["PV1"]
    assert "soc" not in before["H1"]
    assert "soc" not in before["HP1"]

    assert after["B1"]["soc"] != before["B1"]["soc"]


def test_household_rejects_out_of_range_setpoint():
    load = HouseholdLoadDER("H", [5], 0.20, 0.10)
    try:
        load.apply_setpoint(10, 1, 0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_heat_pump_rejects_negative_power():
    hp = HeatPumpDER("HP", [4], 8, 1.0, 0.50)
    try:
        hp.apply_setpoint(-1, 1, 0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_pv_rejects_positive_power():
    pv = PhotovoltaicDER("PV", [20], 1.0)
    try:
        pv.apply_setpoint(1, 1, 0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def run_all_tests():
    tests = [
        test_pv_full_curtailment_range,
        test_pv_partial_curtailment_range,
        test_household_flexibility_range,
        test_heat_pump_range_and_rated_limit,
        test_factory_supports_three_new_types,
        test_interval_disaggregation_supports_nonzero_centered_intervals,
        test_interval_disaggregation_clips_aggregate_request,
        test_all_five_der_types_can_share_one_fleet,
        test_all_der_setpoints_sum_to_aggregate_setpoint,
        test_all_individual_setpoints_stay_in_bounds,
        test_pv_profile_changes_aggregate_flexibility,
        test_storage_soc_updates_but_profile_der_need_no_soc,
        test_household_rejects_out_of_range_setpoint,
        test_heat_pump_rejects_negative_power,
        test_pv_rejects_positive_power,
    ]

    for test in tests:
        test()
        print(f"PASS: {test.__name__}")

    print(f"\nAll {len(tests)} STEP 05 tests passed.")


if __name__ == "__main__":
    run_all_tests()
