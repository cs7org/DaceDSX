import csv
from pathlib import Path

import matplotlib.pyplot as plt
from plotting_utils import time_step_hours, interval_step, interval_fill, format_time_axis

DT = time_step_hours("config.json")


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
CSV_PATH = RESULTS_DIR / "simulation_results.csv"


def load_results():
    if not CSV_PATH.exists():
        raise FileNotFoundError(
            f"{CSV_PATH} not found. Run 'python3 battery_usecase.py' first."
        )

    rows = []
    with CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append({
                "step": int(row["step"]),
                "time_h": float(row["time_h"]),
                "soc_before": float(row["soc_before"]),
                "soc_after": float(row["soc_after"]),
                "p_min_kw": float(row["p_min_kw"]),
                "p_max_kw": float(row["p_max_kw"]),
                "request_kw": float(row["request_kw"]),
                "setpoint_kw": float(row["setpoint_kw"]),
                "unmet_request_kw": float(row["unmet_request_kw"]),
            })
    return rows


def plot_soc(rows):
    time = [rows[0]["time_h"]] + [row["time_h"] + DT for row in rows]
    soc_percent = [rows[0]["soc_before"] * 100] + [
        row["soc_after"] * 100 for row in rows
    ]

    plt.figure(figsize=(8, 4.5))
    plt.plot(time, soc_percent, marker="o")
    format_time_axis(time[:-1], DT)
    plt.ylabel("SOC [%]")
    plt.title("Battery State of Charge")
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "soc_vs_time.png", dpi=220)
    plt.close()


def plot_power_interval(rows):
    time = [row["time_h"] for row in rows]
    request = [row["request_kw"] for row in rows]
    setpoint = [row["setpoint_kw"] for row in rows]
    p_min = [row["p_min_kw"] for row in rows]
    p_max = [row["p_max_kw"] for row in rows]

    plt.figure(figsize=(9, 5))
    interval_fill(time, p_min, p_max, DT, alpha=0.2, label="Feasible power interval")
    interval_step(time, p_min, DT, linestyle="--", label="P_min,H")
    interval_step(time, p_max, DT, linestyle="--", label="P_max,H")
    interval_step(time, request, DT, marker="o", label="Requested power")
    interval_step(time, setpoint, DT, marker="s", label="Executed setpoint")
    plt.axhline(0, linewidth=0.8)
    format_time_axis(time, DT)
    plt.ylabel("Power [kW]")
    plt.title("Request, Setpoint and Feasible Power Interval")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "power_interval.png", dpi=220)
    plt.close()


def plot_unmet_request(rows):
    time = [row["time_h"] for row in rows]
    unmet = [row["unmet_request_kw"] for row in rows]

    plt.figure(figsize=(8, 4.5))
    plt.bar(time, unmet, width=DT, align="edge", edgecolor="white")
    plt.axhline(0, linewidth=0.8)
    format_time_axis(time, DT)
    plt.ylabel("Requested - executed power [kW]")
    plt.title("Unmet Power Request")
    plt.grid(True, axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "unmet_request.png", dpi=220)
    plt.close()


def main():
    rows = load_results()
    if not rows:
        raise ValueError("simulation_results.csv contains no rows")

    RESULTS_DIR.mkdir(exist_ok=True)
    plot_soc(rows)
    plot_power_interval(rows)
    plot_unmet_request(rows)

    print("Plots created:")
    print(f"- {RESULTS_DIR / 'soc_vs_time.png'}")
    print(f"- {RESULTS_DIR / 'power_interval.png'}")
    print(f"- {RESULTS_DIR / 'unmet_request.png'}")


if __name__ == "__main__":
    main()
