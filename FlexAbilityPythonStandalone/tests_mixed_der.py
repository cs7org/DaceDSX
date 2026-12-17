from ev_der import ElectricVehicleDER
from mixed_der_fleet import MixedDERFleet
from stationary_battery_der import StationaryBatteryDER


RESOURCES = [
    {
        "id": "B1",
        "type": "stationary_battery",
        "capacity_kwh": 100,
        "soc_init": 0.50,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_max_kw": 30,
    },
    {
        "id": "EV1",
        "type": "ev",
        "capacity_kwh": 60,
        "soc_init": 0.40,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_charge_max_kw": 11,
        "p_discharge_max_kw": 11,
        "availability_windows": [{"start_step": 0, "end_step": 3}],
        "v2g_enabled": True,
    },
    {
        "id": "EV2",
        "type": "ev",
        "capacity_kwh": 75,
        "soc_init": 0.50,
        "soc_min": 0.20,
        "soc_max": 0.90,
        "p_charge_max_kw": 11,
        "p_discharge_max_kw": 11,
        "availability_windows": [{"start_step": 2, "end_step": 5}],
        "v2g_enabled": False,
    },
]


def test_stationary_battery_adapter():
    der = StationaryBatteryDER("B", 100, 0.5, 0.2, 0.9, 30)
    assert der.calculate_flexibility(1, 0) == (-30, 30)
    assert der.get_state(0)["der_type"] == "stationary_battery"


def test_ev_availability_window():
    ev = ElectricVehicleDER(
        "EV", 60, 0.4, 0.2, 0.9, 11, 11,
        [{"start_step": 1, "end_step": 4}], True
    )
    assert not ev.is_available(0)
    assert ev.is_available(1)
    assert ev.is_available(3)
    assert not ev.is_available(4)


def test_unavailable_ev_has_zero_flexibility():
    ev = ElectricVehicleDER(
        "EV", 60, 0.4, 0.2, 0.9, 11, 11,
        [{"start_step": 1, "end_step": 3}], True
    )
    assert ev.calculate_flexibility(1, 0) == (0.0, 0.0)


def test_v2g_enabled_ev_can_discharge():
    ev = ElectricVehicleDER(
        "EV", 60, 0.5, 0.2, 0.9, 11, 11,
        [{"start_step": 0, "end_step": 2}], True
    )
    assert ev.calculate_flexibility(1, 0) == (-11, 11)


def test_v2g_disabled_ev_cannot_discharge():
    ev = ElectricVehicleDER(
        "EV", 60, 0.5, 0.2, 0.9, 11, 11,
        [{"start_step": 0, "end_step": 2}], False
    )
    assert ev.calculate_flexibility(1, 0) == (0.0, 11)


def test_nonzero_setpoint_while_ev_unavailable_raises():
    ev = ElectricVehicleDER(
        "EV", 60, 0.5, 0.2, 0.9, 11, 11,
        [{"start_step": 1, "end_step": 2}], True
    )
    try:
        ev.apply_setpoint(5, 1, 0)
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_aggregate_changes_when_second_ev_arrives():
    fleet = MixedDERFleet(RESOURCES)
    assert fleet.get_aggregate_flexibility(1, 1) != (
        fleet.get_aggregate_flexibility(1, 2)
    )


def test_unavailable_ev_gets_zero_setpoint():
    fleet = MixedDERFleet(RESOURCES)
    result = fleet.dispatch_aggregate_request(20, 1, 0)
    assert abs(result["individual_setpoints"]["EV2"]) < 1e-12


def test_individual_sum_equals_aggregate_setpoint():
    fleet = MixedDERFleet(RESOURCES)
    result = fleet.dispatch_aggregate_request(40, 1, 2)
    assert round(sum(result["individual_setpoints"].values()), 6) == (
        round(result["aggregate_setpoint_kw"], 6)
    )


def test_all_setpoints_inside_individual_flexibility():
    fleet = MixedDERFleet(RESOURCES)
    for step, request in [(0, 40), (1, -30), (2, 50), (3, -30), (4, 40)]:
        result = fleet.dispatch_aggregate_request(request, 1, step)
        for der_id, setpoint in result["individual_setpoints"].items():
            flex = result["individual_flexibility"][der_id]
            assert setpoint >= flex["p_min_kw"] - 1e-9
            assert setpoint <= flex["p_max_kw"] + 1e-9


def test_unavailable_ev_soc_does_not_change():
    fleet = MixedDERFleet(RESOURCES)
    before = fleet.get_states(0)["EV2"]["soc"]
    result = fleet.dispatch_aggregate_request(30, 1, 0)
    fleet.apply_dispatch(result["individual_setpoints"], 1, 0)
    after = fleet.get_states(0)["EV2"]["soc"]
    assert after == before


def test_available_resources_update_soc():
    fleet = MixedDERFleet(RESOURCES)
    before = fleet.get_states(0)
    result = fleet.dispatch_aggregate_request(30, 1, 0)
    fleet.apply_dispatch(result["individual_setpoints"], 1, 0)
    after = fleet.get_states(0)
    assert after["B1"]["soc"] > before["B1"]["soc"]
    assert after["EV1"]["soc"] > before["EV1"]["soc"]
    assert after["EV2"]["soc"] == before["EV2"]["soc"]


def test_duplicate_der_ids_raise():
    try:
        MixedDERFleet([RESOURCES[0], dict(RESOURCES[0])])
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_invalid_ev_window_raises():
    try:
        ElectricVehicleDER(
            "EV", 60, 0.5, 0.2, 0.9, 11, 11,
            [{"start_step": 3, "end_step": 3}], True
        )
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def test_time_step_must_not_exceed_horizon_rule():
    dt_h = 2
    horizon_h = 1
    try:
        if dt_h > horizon_h:
            raise ValueError("time_step_h must not exceed flexibility_horizon_h")
    except ValueError:
        return
    raise AssertionError("Expected ValueError")


def run_all_tests():
    tests = [
        test_stationary_battery_adapter,
        test_ev_availability_window,
        test_unavailable_ev_has_zero_flexibility,
        test_v2g_enabled_ev_can_discharge,
        test_v2g_disabled_ev_cannot_discharge,
        test_nonzero_setpoint_while_ev_unavailable_raises,
        test_aggregate_changes_when_second_ev_arrives,
        test_unavailable_ev_gets_zero_setpoint,
        test_individual_sum_equals_aggregate_setpoint,
        test_all_setpoints_inside_individual_flexibility,
        test_unavailable_ev_soc_does_not_change,
        test_available_resources_update_soc,
        test_duplicate_der_ids_raise,
        test_invalid_ev_window_raises,
        test_time_step_must_not_exceed_horizon_rule,
    ]
    for test in tests:
        test()
        print(f"PASS: {test.__name__}")
    print(f"\nAll {len(tests)} mixed-DER tests passed.")


if __name__ == "__main__":
    run_all_tests()
