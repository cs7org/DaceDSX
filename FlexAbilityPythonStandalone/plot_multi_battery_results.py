import csv
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
from plotting_utils import time_step_hours, interval_step, interval_fill, format_time_axis

DT = time_step_hours("config_multi_battery.json")


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results_multi_battery"


def read_csv(path):
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def plot_aggregate_flexibility(fleet_rows):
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
    plt.title("Aggregated Flexibility and Aggregate Dispatch")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "aggregate_flexibility.png",
        dpi=220,
    )
    plt.close()


def plot_battery_soc(battery_rows):
    grouped = defaultdict(list)
    for row in battery_rows:
        grouped[row["battery_id"]].append(row)

    plt.figure(figsize=(9, 5))
    for battery_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        x = [0] + [(int(r["step"]) + 1) * DT for r in rows]
        y = [float(rows[0]["soc_before"]) * 100]
        y += [float(r["soc_after"]) * 100 for r in rows]
        plt.plot(x, y, marker="o", label=battery_id)

    format_time_axis(x[:-1], DT)
    plt.ylabel("SOC [%]")
    plt.title("SOC of Individual Batteries")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "battery_soc.png",
        dpi=220,
    )
    plt.close()


def plot_allocation(battery_rows):
    grouped = defaultdict(list)
    for row in battery_rows:
        grouped[row["battery_id"]].append(row)

    plt.figure(figsize=(9, 5))
    for battery_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        steps = [int(r["step"]) * DT for r in rows]
        setpoints = [float(r["setpoint_kw"]) for r in rows]
        interval_step(steps, setpoints, DT, marker="o", label=battery_id)

    plt.axhline(0, linewidth=0.8)
    format_time_axis(steps, DT)
    plt.ylabel("Individual setpoint [kW]")
    plt.title("Disaggregated Battery Setpoints")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        RESULTS_DIR / "disaggregated_setpoints.png",
        dpi=220,
    )
    plt.close()


def main():
    fleet_path = RESULTS_DIR / "fleet_results.csv"
    battery_path = RESULTS_DIR / "battery_results.csv"

    if not fleet_path.exists() or not battery_path.exists():
        raise FileNotFoundError(
            "Run 'python3 multi_battery_usecase.py' first."
        )

    fleet_rows = read_csv(fleet_path)
    battery_rows = read_csv(battery_path)

    plot_aggregate_flexibility(fleet_rows)
    plot_battery_soc(battery_rows)
    plot_allocation(battery_rows)

    print("Plots created:")
    print(f"- {RESULTS_DIR / 'aggregate_flexibility.png'}")
    print(f"- {RESULTS_DIR / 'battery_soc.png'}")
    print(f"- {RESULTS_DIR / 'disaggregated_setpoints.png'}")


if __name__ == "__main__":
    main()
