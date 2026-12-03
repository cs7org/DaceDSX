from der_interface import DistributedEnergyResource


class HeatPumpDER(DistributedEnergyResource):
    """
    Simplified controllable heat-pump load.

    A deterministic baseline power profile represents heat demand.
    The heat pump may reduce/increase electrical power around this baseline,
    subject to a rated electrical power limit.

    This intentionally does NOT yet include a detailed building thermal model,
    indoor temperature dynamics, COP variation, or rebound constraints.
    """

    def __init__(
        self,
        der_id,
        baseline_power_profile_kw,
        rated_power_kw,
        downward_flex_fraction=1.0,
        upward_flex_fraction=0.50,
    ):
        super().__init__(der_id)
        self.baseline_power_profile_kw = [
            float(v) for v in baseline_power_profile_kw
        ]
        self.rated_power_kw = float(rated_power_kw)
        self.downward_flex_fraction = float(downward_flex_fraction)
        self.upward_flex_fraction = float(upward_flex_fraction)
        self.last_setpoint_kw = 0.0
        self._validate()

    def _validate(self):
        if not self.baseline_power_profile_kw:
            raise ValueError("Heat-pump profile must not be empty")
        if any(v < 0 for v in self.baseline_power_profile_kw):
            raise ValueError("Heat-pump baseline values must be >= 0")
        if self.rated_power_kw <= 0:
            raise ValueError("rated_power_kw must be > 0")
        if not 0 <= self.downward_flex_fraction <= 1:
            raise ValueError(
                "downward_flex_fraction must be inside [0, 1]"
            )
        if self.upward_flex_fraction < 0:
            raise ValueError("upward_flex_fraction must be >= 0")

    def _baseline_kw(self, step):
        step = int(step)
        if step < 0 or step >= len(self.baseline_power_profile_kw):
            raise IndexError(f"{self.der_id}: step outside heat-pump profile")
        return self.baseline_power_profile_kw[step]

    def calculate_flexibility(self, horizon_h, step):
        if float(horizon_h) <= 0:
            raise ValueError("horizon_h must be > 0")

        baseline = self._baseline_kw(step)

        p_min = max(
            0.0,
            baseline * (1.0 - self.downward_flex_fraction),
        )
        p_max = min(
            self.rated_power_kw,
            baseline * (1.0 + self.upward_flex_fraction),
        )

        return p_min, p_max

    def apply_setpoint(self, power_kw, dt_h, step):
        if float(dt_h) <= 0:
            raise ValueError("dt_h must be > 0")

        power_kw = float(power_kw)
        p_min, p_max = self.calculate_flexibility(dt_h, step)

        if power_kw < p_min - 1e-9 or power_kw > p_max + 1e-9:
            raise ValueError(
                f"{self.der_id}: heat-pump setpoint {power_kw} kW outside "
                f"[{p_min}, {p_max}] kW"
            )

        self.last_setpoint_kw = power_kw

    def get_state(self, step):
        baseline = self._baseline_kw(step)
        return {
            "der_id": self.der_id,
            "der_type": "heat_pump",
            "available": True,
            "baseline_power_kw": baseline,
            "rated_power_kw": self.rated_power_kw,
            "current_power_kw": self.last_setpoint_kw,
        }
