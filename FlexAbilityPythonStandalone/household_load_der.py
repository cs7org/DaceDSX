from der_interface import DistributedEnergyResource


class HouseholdLoadDER(DistributedEnergyResource):
    """
    Simplified flexible household load.

    The household has a deterministic base-load profile. A fraction of this
    load may be shifted up/down instantaneously around the baseline.

    This intentionally does NOT model individual appliances, rebound,
    or energy-neutrality across multiple time steps.
    """

    def __init__(
        self,
        der_id,
        base_load_profile_kw,
        downward_flex_fraction=0.20,
        upward_flex_fraction=0.10,
    ):
        super().__init__(der_id)
        self.base_load_profile_kw = [float(v) for v in base_load_profile_kw]
        self.downward_flex_fraction = float(downward_flex_fraction)
        self.upward_flex_fraction = float(upward_flex_fraction)
        self.last_setpoint_kw = 0.0
        self._validate()

    def _validate(self):
        if not self.base_load_profile_kw:
            raise ValueError("Household profile must not be empty")
        if any(v < 0 for v in self.base_load_profile_kw):
            raise ValueError("Household load values must be >= 0")
        if not 0 <= self.downward_flex_fraction <= 1:
            raise ValueError(
                "downward_flex_fraction must be inside [0, 1]"
            )
        if self.upward_flex_fraction < 0:
            raise ValueError("upward_flex_fraction must be >= 0")

    def _baseline_kw(self, step):
        step = int(step)
        if step < 0 or step >= len(self.base_load_profile_kw):
            raise IndexError(f"{self.der_id}: step outside household profile")
        return self.base_load_profile_kw[step]

    def calculate_flexibility(self, horizon_h, step):
        if float(horizon_h) <= 0:
            raise ValueError("horizon_h must be > 0")

        baseline = self._baseline_kw(step)

        p_min = baseline * (1.0 - self.downward_flex_fraction)
        p_max = baseline * (1.0 + self.upward_flex_fraction)

        return p_min, p_max

    def apply_setpoint(self, power_kw, dt_h, step):
        if float(dt_h) <= 0:
            raise ValueError("dt_h must be > 0")

        power_kw = float(power_kw)
        p_min, p_max = self.calculate_flexibility(dt_h, step)

        if power_kw < p_min - 1e-9 or power_kw > p_max + 1e-9:
            raise ValueError(
                f"{self.der_id}: load setpoint {power_kw} kW outside "
                f"[{p_min}, {p_max}] kW"
            )

        self.last_setpoint_kw = power_kw

    def get_state(self, step):
        baseline = self._baseline_kw(step)
        return {
            "der_id": self.der_id,
            "der_type": "household_load",
            "available": True,
            "baseline_power_kw": baseline,
            "current_power_kw": self.last_setpoint_kw,
        }
