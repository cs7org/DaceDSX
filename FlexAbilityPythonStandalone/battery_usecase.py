import csv
import json
import math
from pathlib import Path


EPS = 1e-9


class Battery:
    """
    Simplified stationary battery model for the first FlexAbility-style use case.

    Sign convention:
        power > 0  -> charging / grid import
        power < 0  -> discharging / grid export

    Deliberate simplifications in this version:
        - 100% charge/discharge efficiency
        - no self-discharge, degradation, temperature or ramp-rate model
        - symmetric rated charge/discharge power
        - no baseline, optimization, aggregation or communication layer
    """

    def __init__(self, capacity_kwh, soc, soc_min, soc_max, p_max_kw):
        self.capacity_kwh = float(capacity_kwh)
        self.soc = float(soc)
        self.soc_min = float(soc_min)
        self.soc_max = float(soc_max)
        self.p_max_kw = float(p_max_kw)
        self._validate()

    def _validate(self):
        values = [
            self.capacity_kwh,
            self.soc,
            self.soc_min,
            self.soc_max,
            self.p_max_kw,
        ]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Battery parameters must be finite numbers")
        if self.capacity_kwh <= 0:
            raise ValueError("capacity_kwh must be > 0")
        if not 0 <= self.soc_min < self.soc_max <= 1:
            raise ValueError("Require 0 <= soc_min < soc_max <= 1")
        if not self.soc_min <= self.soc <= self.soc_max:
            raise ValueError("Initial SOC must be inside [soc_min, soc_max]")
        if self.p_max_kw <= 0:
            raise ValueError("p_max_kw must be > 0")

    @property
    def energy_kwh(self):
        return self.soc * self.capacity_kwh

    @property
    def energy_min_kwh(self):
        return self.soc_min * self.capacity_kwh

    @property
    def energy_max_kwh(self):
        return self.soc_max * self.capacity_kwh

    @property
    def charge_headroom_kwh(self):
        """Energy that can still be absorbed before SOC_max is reached."""
        return max(0.0, self.energy_max_kwh - self.energy_kwh)

    @property
    def discharge_headroom_kwh(self):
        """Energy that can still be released before SOC_min is reached."""
        return max(0.0, self.energy_kwh - self.energy_min_kwh)

    def calculate_flexibility(self, horizon_h):
        """
        Return the feasible constant-power interval [P_min,H, P_max,H].

        Important:
        This is the physically feasible absolute power interval for the selected
        horizon H. It is not yet baseline-relative flexibility.
        """
        horizon_h = float(horizon_h)
        if not math.isfinite(horizon_h) or horizon_h <= 0:
            raise ValueError("horizon_h must be a finite number > 0")

        charge_power_from_energy_kw = self.charge_headroom_kwh / horizon_h
        discharge_power_from_energy_kw = self.discharge_headroom_kwh / horizon_h

        p_max = min(self.p_max_kw, charge_power_from_energy_kw)
        p_min = -min(self.p_max_kw, discharge_power_from_energy_kw)

        # Avoid negative zero in outputs.
        if abs(p_min) < EPS:
            p_min = 0.0
        if abs(p_max) < EPS:
            p_max = 0.0

        return p_min, p_max

    def dispatch(self, request_kw, horizon_h):
        """Clip an absolute power request to the current feasible power interval."""
        request_kw = float(request_kw)
        if not math.isfinite(request_kw):
            raise ValueError("request_kw must be a finite number")

        p_min, p_max = self.calculate_flexibility(horizon_h)
        setpoint_kw = max(p_min, min(request_kw, p_max))
        return setpoint_kw, p_min, p_max

    def update_soc(self, power_kw, dt_h):
        """
        Apply constant power for dt_h and update SOC.

        A final SOC clamp is retained only as a safety guard. In the normal
        simulation path it should never activate because dispatch() already
        enforces a horizon-feasible setpoint and dt_h <= horizon_h.
        Returns True if this safety guard had to modify the target energy.
        """
        power_kw = float(power_kw)
        dt_h = float(dt_h)

        if not math.isfinite(power_kw):
            raise ValueError("power_kw must be a finite number")
        if not math.isfinite(dt_h) or dt_h <= 0:
            raise ValueError("dt_h must be a finite number > 0")

        target_energy_kwh = self.energy_kwh + power_kw * dt_h
        bounded_energy_kwh = max(
            self.energy_min_kwh,
            min(target_energy_kwh, self.energy_max_kwh),
        )
        state_clipped = abs(bounded_energy_kwh - target_energy_kwh) > EPS
        self.soc = bounded_energy_kwh / self.capacity_kwh
        return state_clipped


def load_config():
    path = Path(__file__).resolve().parent / "config.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_simulation_settings(scfg):
    horizon_h = float(scfg["flexibility_horizon_h"])
    dt_h = float(scfg["time_step_h"])
    requests = scfg["requests_kw"]

    if not math.isfinite(horizon_h) or horizon_h <= 0:
        raise ValueError("flexibility_horizon_h must be > 0")
    if not math.isfinite(dt_h) or dt_h <= 0:
        raise ValueError("time_step_h must be > 0")

    # A power declared feasible for H is guaranteed safe only when it is
    # actually applied for no longer than H.
    if dt_h - horizon_h > EPS:
        raise ValueError(
            "time_step_h must be <= flexibility_horizon_h in this simplified model"
        )

    if not isinstance(requests, list) or not requests:
        raise ValueError("requests_kw must be a non-empty list")

    for request in requests:
        value = float(request)
        if not math.isfinite(value):
            raise ValueError("Every request in requests_kw must be finite")

    return horizon_h, dt_h, requests


def run_simulation():
    cfg = load_config()
    bcfg = cfg["battery"]
    scfg = cfg["simulation"]

    battery = Battery(
        capacity_kwh=bcfg["capacity_kwh"],
        soc=bcfg["soc_init"],
        soc_min=bcfg["soc_min"],
        soc_max=bcfg["soc_max"],
        p_max_kw=bcfg["p_max_kw"],
    )

    horizon_h, dt_h, requests = validate_simulation_settings(scfg)
    rows = []

    for step, request_kw in enumerate(requests):
        request_kw = float(request_kw)
        time_h = step * dt_h

        soc_before = battery.soc
        energy_before = battery.energy_kwh
        charge_headroom = battery.charge_headroom_kwh
        discharge_headroom = battery.discharge_headroom_kwh

        setpoint_kw, p_min, p_max = battery.dispatch(
            request_kw=request_kw,
            horizon_h=horizon_h,
        )

        request_clipped = abs(setpoint_kw - request_kw) > EPS
        unmet_request_kw = request_kw - setpoint_kw

        state_clipped = battery.update_soc(setpoint_kw, dt_h)

        # In a correct normal simulation this must not happen. Raising here
        # makes a model inconsistency visible instead of silently hiding it.
        if state_clipped:
            raise RuntimeError(
                "SOC safety clamp activated after dispatch. "
                "Check horizon/time-step consistency."
            )

        rows.append({
            "step": step,
            "time_h": round(time_h, 6),
            "soc_before": round(soc_before, 6),
            "energy_before_kwh": round(energy_before, 6),
            "charge_headroom_kwh": round(charge_headroom, 6),
            "discharge_headroom_kwh": round(discharge_headroom, 6),
            "p_min_kw": round(p_min, 6),
            "p_max_kw": round(p_max, 6),
            "feasible_width_kw": round(p_max - p_min, 6),
            "request_kw": round(request_kw, 6),
            "setpoint_kw": round(setpoint_kw, 6),
            "unmet_request_kw": round(unmet_request_kw, 6),
            "request_clipped": request_clipped,
            "soc_after": round(battery.soc, 6),
            "energy_after_kwh": round(battery.energy_kwh, 6),
        })

    output_dir = Path(__file__).resolve().parent / "results"
    output_dir.mkdir(exist_ok=True)

    csv_path = output_dir / "simulation_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    summary_path = output_dir / "summary.txt"
    with summary_path.open("w", encoding="utf-8") as f:
        f.write("UC-BESS-01: Simplified stationary battery use case\n")
        f.write("Interpretation: [P_min,H, P_max,H] is an absolute feasible power interval.\n")
        f.write("Sign convention: P>0 charging/import, P<0 discharging/export.\n")
        f.write("Assumption: efficiency = 100% in this deliberately simplified version.\n\n")
        for row in rows:
            f.write(
                f"Step {row['step']} (t={row['time_h']:.1f} h): "
                f"SOC {row['soc_before']*100:.1f}% -> {row['soc_after']*100:.1f}% | "
                f"feasible P=[{row['p_min_kw']:.1f}, {row['p_max_kw']:.1f}] kW | "
                f"request={row['request_kw']:.1f} kW -> "
                f"setpoint={row['setpoint_kw']:.1f} kW | "
                f"unmet={row['unmet_request_kw']:.1f} kW | "
                f"request_clipped={row['request_clipped']}\n"
            )

    print("Simulation finished.")
    print(f"Results: {csv_path}")
    for row in rows:
        print(
            f"Step {row['step']}: "
            f"SOC {row['soc_before']*100:.1f}% -> {row['soc_after']*100:.1f}% | "
            f"feasible P [{row['p_min_kw']:.1f}, {row['p_max_kw']:.1f}] kW | "
            f"request {row['request_kw']:.1f} kW -> "
            f"setpoint {row['setpoint_kw']:.1f} kW | "
            f"unmet {row['unmet_request_kw']:.1f} kW | "
            f"clipped={row['request_clipped']}"
        )


if __name__ == "__main__":
    run_simulation()
