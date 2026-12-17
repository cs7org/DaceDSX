import csv
import json
from pathlib import Path

from mixed_der_fleet import MixedDERFleet


def load_config():
    path = Path(__file__).resolve().parent / "config_mixed_der.json"
    return json.loads(path.read_text(encoding="utf-8"))


def run_simulation():
    cfg = load_config()
    fleet = MixedDERFleet(cfg["resources"])
    scfg = cfg["simulation"]

    horizon_h = float(scfg["flexibility_horizon_h"])
    dt_h = float(scfg["time_step_h"])
    requests = scfg["aggregate_requests_kw"]

    if horizon_h <= 0:
        raise ValueError("flexibility_horizon_h must be > 0")
    if dt_h <= 0:
        raise ValueError("time_step_h must be > 0")
    if dt_h > horizon_h:
        raise ValueError(
            "time_step_h must not exceed flexibility_horizon_h"
        )

    fleet_rows = []
    der_rows = []

    for step, request_kw in enumerate(requests):
        before = fleet.get_states(step)
        dispatch = fleet.dispatch_aggregate_request(
            request_kw=request_kw,
            horizon_h=horizon_h,
            step=step,
        )
        fleet.apply_dispatch(
            dispatch["individual_setpoints"],
            dt_h=dt_h,
            step=step,
        )
        after = fleet.get_states(step)

        fleet_rows.append({
            "step": step,
            "aggregate_p_min_kw": round(dispatch["aggregate_p_min_kw"], 6),
            "aggregate_p_max_kw": round(dispatch["aggregate_p_max_kw"], 6),
            "aggregate_request_kw": round(dispatch["aggregate_request_kw"], 6),
            "aggregate_setpoint_kw": round(dispatch["aggregate_setpoint_kw"], 6),
            "clipped": dispatch["clipped"],
        })

        for der_id in fleet.resources:
            flex = dispatch["individual_flexibility"][der_id]
            der_rows.append({
                "step": step,
                "der_id": der_id,
                "der_type": before[der_id]["der_type"],
                "available": before[der_id]["available"],
                "soc_before": round(before[der_id]["soc"], 6),
                "p_min_kw": round(flex["p_min_kw"], 6),
                "p_max_kw": round(flex["p_max_kw"], 6),
                "setpoint_kw": round(
                    dispatch["individual_setpoints"][der_id], 6
                ),
                "soc_after": round(after[der_id]["soc"], 6),
            })

    output_dir = Path(__file__).resolve().parent / "results_mixed_der"
    output_dir.mkdir(exist_ok=True)

    with (output_dir / "mixed_fleet_results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fleet_rows[0].keys())
        writer.writeheader()
        writer.writerows(fleet_rows)

    with (output_dir / "mixed_der_results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=der_rows[0].keys())
        writer.writeheader()
        writer.writerows(der_rows)

    with (output_dir / "summary_mixed_der.txt").open(
        "w", encoding="utf-8"
    ) as f:
        for fleet_row in fleet_rows:
            step = fleet_row["step"]
            f.write(
                f"Step {step}: FA_agg=["
                f"{fleet_row['aggregate_p_min_kw']:.2f}, "
                f"{fleet_row['aggregate_p_max_kw']:.2f}] kW | "
                f"request={fleet_row['aggregate_request_kw']:.2f} kW -> "
                f"setpoint={fleet_row['aggregate_setpoint_kw']:.2f} kW | "
                f"clipped={fleet_row['clipped']}\n"
            )
            for row in der_rows:
                if row["step"] == step:
                    f.write(
                        f"  {row['der_id']} ({row['der_type']}): "
                        f"available={row['available']} | "
                        f"SOC {row['soc_before']*100:.1f}% -> "
                        f"{row['soc_after']*100:.1f}% | "
                        f"FA=[{row['p_min_kw']:.2f}, "
                        f"{row['p_max_kw']:.2f}] kW | "
                        f"setpoint={row['setpoint_kw']:.2f} kW\n"
                    )

    print("Mixed-DER simulation finished.")
    for fleet_row in fleet_rows:
        step = fleet_row["step"]
        print(
            f"Step {step}: FA_agg ["
            f"{fleet_row['aggregate_p_min_kw']:.2f}, "
            f"{fleet_row['aggregate_p_max_kw']:.2f}] kW | "
            f"request {fleet_row['aggregate_request_kw']:.2f} kW -> "
            f"setpoint {fleet_row['aggregate_setpoint_kw']:.2f} kW | "
            f"clipped={fleet_row['clipped']}"
        )
        for row in der_rows:
            if row["step"] == step:
                print(
                    f"  {row['der_id']} ({row['der_type']}): "
                    f"available={row['available']} | "
                    f"SOC {row['soc_before']*100:.1f}% -> "
                    f"{row['soc_after']*100:.1f}% | "
                    f"setpoint {row['setpoint_kw']:.2f} kW"
                )


if __name__ == "__main__":
    run_simulation()
