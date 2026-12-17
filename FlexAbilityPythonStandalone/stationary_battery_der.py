from battery_usecase import Battery
from der_interface import DistributedEnergyResource


class StationaryBatteryDER(DistributedEnergyResource):
    """Adapter exposing the validated Battery class through the DER interface."""

    def __init__(self, der_id, capacity_kwh, soc, soc_min, soc_max, p_max_kw):
        super().__init__(der_id)
        self.battery = Battery(
            capacity_kwh=capacity_kwh,
            soc=soc,
            soc_min=soc_min,
            soc_max=soc_max,
            p_max_kw=p_max_kw,
        )

    def calculate_flexibility(self, horizon_h, step):
        return self.battery.calculate_flexibility(horizon_h)

    def apply_setpoint(self, power_kw, dt_h, step):
        if dt_h <= 0:
            raise ValueError("dt_h must be > 0")

        # The dt-based interval is at least as permissive as a longer
        # flexibility-horizon interval when dt <= horizon.
        p_min, p_max = self.battery.calculate_flexibility(dt_h)
        power_kw = float(power_kw)

        if power_kw < p_min - 1e-9 or power_kw > p_max + 1e-9:
            raise ValueError(
                f"{self.der_id}: setpoint {power_kw} kW outside "
                f"[{p_min}, {p_max}] kW"
            )

        self.battery.update_soc(power_kw, dt_h)

    def get_state(self, step):
        return {
            "der_id": self.der_id,
            "der_type": "stationary_battery",
            "available": True,
            "soc": self.battery.soc,
            "energy_kwh": self.battery.energy_kwh,
        }
