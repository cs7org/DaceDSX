import csv
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
from plotting_utils import time_step_hours, interval_step, interval_fill, format_time_axis

DT = time_step_hours("config_all_der.json")


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results_all_der"


def read_csv(path):
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    fleet_rows = read_csv(
        RESULTS_DIR / "all_der_fleet_results.csv"
    )
    der_rows = read_csv(
        RESULTS_DIR / "all_der_results.csv"
    )

    # 1) Aggregate flexibility
    steps = [int(r["step"]) * DT for r in fleet_rows]
    p_min = [float(r["aggregate_p_min_kw"]) for r in fleet_rows]
    p_max = [float(r["aggregate_p_max_kw"]) for r in fleet_rows]
    request = [float(r["aggregate_request_kw"]) for r in fleet_rows]
    setpoint = [float(r["aggregate_setpoint_kw"]) for r in fleet_rows]

    plt.figure(figsize=(9, 5))
    interval_fill(
        steps, p_min, p_max, DT, alpha=0.2,
        label="Aggregated feasible flexibility"
    )
    interval_step(steps, p_min, DT, linestyle="--", label="Aggregate P_min")
    interval_step(steps, p_max, DT, linestyle="--", label="Aggregate P_max")
    interval_step(steps, request, DT, marker="o", label="Aggregate request")
    interval_step(steps, setpoint, DT, marker="s", label="Aggregate setpoint")
    plt.axhline(0, linewidth=0.8)
    format_time_axis(steps, DT)
    plt.ylabel("Power [kW]")
    plt.title("Aggregated Flexibility Across Five DER Types")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "all_der_aggregate_flexibility.png",
        dpi=220,
    )
    plt.close()

    # Group by DER
    grouped = defaultdict(list)
    for row in der_rows:
        grouped[row["der_id"]].append(row)

    # 2) Individual setpoints
    plt.figure(figsize=(9, 5))
    for der_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        interval_step(
            [int(r["step"]) * DT for r in rows],
            [float(r["setpoint_kw"]) for r in rows], DT,
            marker="o",
            label=der_id,
        )
    plt.axhline(0, linewidth=0.8)
    format_time_axis(steps, DT)
    plt.ylabel("DER setpoint [kW]")
    plt.title("Disaggregated Setpoints Across All DER Types")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "all_der_setpoints.png",
        dpi=220,
    )
    plt.close()

    # 3) Storage SOC only
    plt.figure(figsize=(9, 5))
    for der_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        if rows[0]["soc_before"] == "":
            continue

        x = [0] + [(int(r["step"]) + 1) * DT for r in rows]
        y = [float(rows[0]["soc_before"]) * 100] + [
            float(r["soc_after"]) * 100
            for r in rows
        ]
        plt.plot(x, y, marker="o", label=der_id)

    format_time_axis(steps, DT)
    plt.ylabel("SOC [%]")
    plt.title("SOC of Storage-Based DERs")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "storage_soc.png",
        dpi=220,
    )
    plt.close()

    # 4) Profile-based DER baseline vs setpoint
    plt.figure(figsize=(9, 5))
    for der_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        der_type = rows[0]["der_type"]
        if der_type not in {"pv", "household_load", "heat_pump"}:
            continue

        x = [int(r["step"]) * DT for r in rows]
        baseline = [float(r["baseline_power_kw"]) for r in rows]
        actual = [float(r["setpoint_kw"]) for r in rows]

        interval_step(
            x, baseline, DT,
            linestyle="--",
            label=f"{der_id} baseline"
        )
        interval_step(
            x, actual, DT,
            marker="o",
            label=f"{der_id} setpoint"
        )

    plt.axhline(0, linewidth=0.8)
    format_time_axis(steps, DT)
    plt.ylabel("Power [kW]")
    plt.title("PV, Household Load and Heat-Pump Operation")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "profile_der_operation.png",
        dpi=220,
    )
    plt.close()

    print("Plots created:")
    for name in [
        "all_der_aggregate_flexibility.png",
        "all_der_setpoints.png",
        "storage_soc.png",
        "profile_der_operation.png",
    ]:
        print(f"- {RESULTS_DIR / name}")


if __name__ == "__main__":
    main()
