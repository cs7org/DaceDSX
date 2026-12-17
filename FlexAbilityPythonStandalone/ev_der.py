from der_interface import DistributedEnergyResource


class ElectricVehicleDER(DistributedEnergyResource):
    """Simplified EV model with connection availability and optional V2G.

    Availability windows follow:
        start_step <= step < end_step

    Not yet included: trip consumption, departure target SOC, uncertain
    arrival/departure, efficiency, or degradation.
    """

    def __init__(
        self,
        der_id,
        capacity_kwh,
        soc,
        soc_min,
        soc_max,
        p_charge_max_kw,
        p_discharge_max_kw,
        availability_windows,
        v2g_enabled=True,
    ):
        super().__init__(der_id)
        self.capacity_kwh = float(capacity_kwh)
        self.soc = float(soc)
        self.soc_min = float(soc_min)
        self.soc_max = float(soc_max)
        self.p_charge_max_kw = float(p_charge_max_kw)
        self.p_discharge_max_kw = float(p_discharge_max_kw)
        self.v2g_enabled = bool(v2g_enabled)
        self.availability_windows = [
            {
                "start_step": int(w["start_step"]),
                "end_step": int(w["end_step"]),
            }
            for w in availability_windows
        ]
        self._validate()

    def _validate(self):
        if self.capacity_kwh <= 0:
            raise ValueError("capacity_kwh must be > 0")
        if not 0 <= self.soc_min < self.soc_max <= 1:
            raise ValueError("Require 0 <= soc_min < soc_max <= 1")
        if not self.soc_min <= self.soc <= self.soc_max:
            raise ValueError("Initial SOC must be inside [soc_min, soc_max]")
        if self.p_charge_max_kw < 0 or self.p_discharge_max_kw < 0:
            raise ValueError("EV power limits must be >= 0")

        for w in self.availability_windows:
            if w["start_step"] < 0:
                raise ValueError("availability start_step must be >= 0")
            if w["end_step"] <= w["start_step"]:
                raise ValueError("availability requires end_step > start_step")

    @property
    def energy_kwh(self):
        return self.soc * self.capacity_kwh

    @property
    def energy_min_kwh(self):
        return self.soc_min * self.capacity_kwh

    @property
    def energy_max_kwh(self):
        return self.soc_max * self.capacity_kwh

    def is_available(self, step):
        step = int(step)
        return any(
            w["start_step"] <= step < w["end_step"]
            for w in self.availability_windows
        )

    def calculate_flexibility(self, horizon_h, step):
        horizon_h = float(horizon_h)
        if horizon_h <= 0:
            raise ValueError("horizon_h must be > 0")

        if not self.is_available(step):
            return 0.0, 0.0

        charge_energy = self.energy_max_kwh - self.energy_kwh
        discharge_energy = self.energy_kwh - self.energy_min_kwh

        p_max = min(
            self.p_charge_max_kw,
            charge_energy / horizon_h,
        )

        if self.v2g_enabled:
            p_min = -min(
                self.p_discharge_max_kw,
                discharge_energy / horizon_h,
            )
        else:
            p_min = 0.0

        return p_min, p_max

    def apply_setpoint(self, power_kw, dt_h, step):
        dt_h = float(dt_h)
        if dt_h <= 0:
            raise ValueError("dt_h must be > 0")

        power_kw = float(power_kw)

        if not self.is_available(step):
            if abs(power_kw) > 1e-9:
                raise ValueError(
                    f"{self.der_id}: non-zero setpoint while unavailable"
                )
            return

        p_min, p_max = self.calculate_flexibility(dt_h, step)
        if power_kw < p_min - 1e-9 or power_kw > p_max + 1e-9:
            raise ValueError(
                f"{self.der_id}: setpoint {power_kw} kW outside "
                f"[{p_min}, {p_max}] kW"
            )

        new_energy = self.energy_kwh + power_kw * dt_h
        new_energy = max(
            self.energy_min_kwh,
            min(new_energy, self.energy_max_kwh),
        )
        self.soc = new_energy / self.capacity_kwh

    def get_state(self, step):
        return {
            "der_id": self.der_id,
            "der_type": "ev",
            "available": self.is_available(step),
            "soc": self.soc,
            "energy_kwh": self.energy_kwh,
            "v2g_enabled": self.v2g_enabled,
        }
