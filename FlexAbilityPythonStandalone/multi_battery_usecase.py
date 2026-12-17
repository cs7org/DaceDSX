import csv
import json
from pathlib import Path

from fleet_model import BatteryFleet


def load_config():
    path = Path(__file__).resolve().parent / "config_multi_battery.json"
    return json.loads(path.read_text(encoding="utf-8"))


def run_simulation():
    cfg = load_config()
    fleet = BatteryFleet(cfg["batteries"])

    scfg = cfg["simulation"]
    horizon_h = scfg["flexibility_horizon_h"]
    dt_h = scfg["time_step_h"]
    aggregate_requests_kw = scfg["aggregate_requests_kw"]

    fleet_rows = []
    battery_rows = []

    for step, aggregate_request_kw in enumerate(aggregate_requests_kw):
        soc_before = fleet.get_soc()

        dispatch = fleet.dispatch_aggregate_request(
            request_kw=aggregate_request_kw,
            horizon_h=horizon_h,
        )

        fleet.update_soc(
            individual_setpoints=dispatch["individual_setpoints"],
            dt_h=dt_h,
        )
        soc_after = fleet.get_soc()

        fleet_rows.append({
            "step": step,
            "aggregate_p_min_kw": round(dispatch["aggregate_p_min_kw"], 6),
            "aggregate_p_max_kw": round(dispatch["aggregate_p_max_kw"], 6),
            "aggregate_request_kw": round(dispatch["aggregate_request_kw"], 6),
            "aggregate_setpoint_kw": round(dispatch["aggregate_setpoint_kw"], 6),
            "clipped": dispatch["clipped"],
        })

        for battery_id in fleet.batteries:
            flex = dispatch["individual_flexibility"][battery_id]
            setpoint = dispatch["individual_setpoints"][battery_id]

            battery_rows.append({
                "step": step,
                "battery_id": battery_id,
                "soc_before": round(soc_before[battery_id], 6),
                "p_min_kw": round(flex["p_min_kw"], 6),
                "p_max_kw": round(flex["p_max_kw"], 6),
                "setpoint_kw": round(setpoint, 6),
                "soc_after": round(soc_after[battery_id], 6),
            })

    output_dir = Path(__file__).resolve().parent / "results_multi_battery"
    output_dir.mkdir(exist_ok=True)

    with (output_dir / "fleet_results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fleet_rows[0].keys())
        writer.writeheader()
        writer.writerows(fleet_rows)

    with (output_dir / "battery_results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=battery_rows[0].keys())
        writer.writeheader()
        writer.writerows(battery_rows)

    with (output_dir / "summary_multi_battery.txt").open(
        "w", encoding="utf-8"
    ) as f:
        for fleet_row in fleet_rows:
            step = fleet_row["step"]
            f.write(
                f"Step {step}: "
                f"FA_agg=[{fleet_row['aggregate_p_min_kw']:.2f}, "
                f"{fleet_row['aggregate_p_max_kw']:.2f}] kW | "
                f"request={fleet_row['aggregate_request_kw']:.2f} kW -> "
                f"setpoint={fleet_row['aggregate_setpoint_kw']:.2f} kW | "
                f"clipped={fleet_row['clipped']}\n"
            )

            for row in battery_rows:
                if row["step"] == step:
                    f.write(
                        f"  {row['battery_id']}: "
                        f"SOC {row['soc_before']*100:.1f}% -> "
                        f"{row['soc_after']*100:.1f}% | "
                        f"FA=[{row['p_min_kw']:.2f}, "
                        f"{row['p_max_kw']:.2f}] kW | "
                        f"setpoint={row['setpoint_kw']:.2f} kW\n"
                    )

    print("Multi-battery simulation finished.")
    for fleet_row in fleet_rows:
        print(
            f"Step {fleet_row['step']}: "
            f"FA_agg [{fleet_row['aggregate_p_min_kw']:.2f}, "
            f"{fleet_row['aggregate_p_max_kw']:.2f}] kW | "
            f"request {fleet_row['aggregate_request_kw']:.2f} kW -> "
            f"setpoint {fleet_row['aggregate_setpoint_kw']:.2f} kW | "
            f"clipped={fleet_row['clipped']}"
        )

        for row in battery_rows:
            if row["step"] == fleet_row["step"]:
                print(
                    f"  {row['battery_id']}: "
                    f"SOC {row['soc_before']*100:.1f}% -> "
                    f"{row['soc_after']*100:.1f}% | "
                    f"setpoint {row['setpoint_kw']:.2f} kW"
                )


if __name__ == "__main__":
    run_simulation()
