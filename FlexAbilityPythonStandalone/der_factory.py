from ev_der import ElectricVehicleDER
from heat_pump_der import HeatPumpDER
from household_load_der import HouseholdLoadDER
from pv_der import PhotovoltaicDER
from stationary_battery_der import StationaryBatteryDER


def create_der(spec):
    der_type = spec["type"]

    if der_type == "stationary_battery":
        return StationaryBatteryDER(
            der_id=spec["id"],
            capacity_kwh=spec["capacity_kwh"],
            soc=spec["soc_init"],
            soc_min=spec["soc_min"],
            soc_max=spec["soc_max"],
            p_max_kw=spec["p_max_kw"],
        )

    if der_type == "ev":
        return ElectricVehicleDER(
            der_id=spec["id"],
            capacity_kwh=spec["capacity_kwh"],
            soc=spec["soc_init"],
            soc_min=spec["soc_min"],
            soc_max=spec["soc_max"],
            p_charge_max_kw=spec["p_charge_max_kw"],
            p_discharge_max_kw=spec["p_discharge_max_kw"],
            availability_windows=spec["availability_windows"],
            v2g_enabled=spec.get("v2g_enabled", True),
        )

    if der_type == "pv":
        return PhotovoltaicDER(
            der_id=spec["id"],
            available_power_profile_kw=spec["available_power_profile_kw"],
            max_curtailment_fraction=spec.get(
                "max_curtailment_fraction",
                1.0,
            ),
        )

    if der_type == "household_load":
        return HouseholdLoadDER(
            der_id=spec["id"],
            base_load_profile_kw=spec["base_load_profile_kw"],
            downward_flex_fraction=spec.get(
                "downward_flex_fraction",
                0.20,
            ),
            upward_flex_fraction=spec.get(
                "upward_flex_fraction",
                0.10,
            ),
        )

    if der_type == "heat_pump":
        return HeatPumpDER(
            der_id=spec["id"],
            baseline_power_profile_kw=spec["baseline_power_profile_kw"],
            rated_power_kw=spec["rated_power_kw"],
            downward_flex_fraction=spec.get(
                "downward_flex_fraction",
                1.0,
            ),
            upward_flex_fraction=spec.get(
                "upward_flex_fraction",
                0.50,
            ),
        )

    raise ValueError(f"Unsupported DER type: {der_type}")
