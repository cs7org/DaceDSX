from der_interface import DistributedEnergyResource


class PhotovoltaicDER(DistributedEnergyResource):
    """
    Simplified PV model.

    Sign convention:
        power < 0 -> generation injected into the grid

    The available PV profile is given as positive generation magnitudes.
    Example: available_power_profile_kw = [20, 30]
    means up to -20 kW / -30 kW grid injection.

    max_curtailment_fraction:
        0.0 -> no curtailment
        1.0 -> full curtailment down to 0 kW is allowed
    """

    def __init__(
        self,
        der_id,
        available_power_profile_kw,
        max_curtailment_fraction=1.0,
    ):
        super().__init__(der_id)
        self.available_power_profile_kw = [
            float(v) for v in available_power_profile_kw
        ]
        self.max_curtailment_fraction = float(max_curtailment_fraction)
        self.last_setpoint_kw = 0.0
        self._validate()

    def _validate(self):
        if not self.available_power_profile_kw:
            raise ValueError("PV profile must not be empty")
        if any(v < 0 for v in self.available_power_profile_kw):
            raise ValueError("PV available power values must be >= 0")
        if not 0 <= self.max_curtailment_fraction <= 1:
            raise ValueError(
                "max_curtailment_fraction must be inside [0, 1]"
            )

    def _available_generation_kw(self, step):
        step = int(step)
        if step < 0 or step >= len(self.available_power_profile_kw):
            raise IndexError(f"{self.der_id}: step outside PV profile")
        return self.available_power_profile_kw[step]

    def calculate_flexibility(self, horizon_h, step):
        if float(horizon_h) <= 0:
            raise ValueError("horizon_h must be > 0")

        available_kw = self._available_generation_kw(step)

        # Full generation is the most negative feasible power.
        p_min = -available_kw

        # Curtailment moves the operating point toward zero.
        p_max = -available_kw * (1.0 - self.max_curtailment_fraction)

        return p_min, p_max

    def apply_setpoint(self, power_kw, dt_h, step):
        if float(dt_h) <= 0:
            raise ValueError("dt_h must be > 0")

        power_kw = float(power_kw)
        p_min, p_max = self.calculate_flexibility(dt_h, step)

        if power_kw < p_min - 1e-9 or power_kw > p_max + 1e-9:
            raise ValueError(
                f"{self.der_id}: PV setpoint {power_kw} kW outside "
                f"[{p_min}, {p_max}] kW"
            )

        self.last_setpoint_kw = power_kw

    def get_state(self, step):
        available_kw = self._available_generation_kw(step)
        return {
            "der_id": self.der_id,
            "der_type": "pv",
            "available": available_kw > 0,
            "available_generation_kw": available_kw,
            "baseline_power_kw": -available_kw,
            "current_power_kw": self.last_setpoint_kw,
        }
