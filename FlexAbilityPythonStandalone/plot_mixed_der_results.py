import csv
from collections import defaultdict
from pathlib import Path
import matplotlib.pyplot as plt
from plotting_utils import time_step_hours, interval_step, interval_fill, format_time_axis

DT = time_step_hours("config_mixed_der.json")


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results_mixed_der"


def read_csv(path):
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    fleet_rows = read_csv(RESULTS_DIR / "mixed_fleet_results.csv")
    der_rows = read_csv(RESULTS_DIR / "mixed_der_results.csv")

    steps = [int(r["step"]) * DT for r in fleet_rows]
    p_min = [float(r["aggregate_p_min_kw"]) for r in fleet_rows]
    p_max = [float(r["aggregate_p_max_kw"]) for r in fleet_rows]
    request = [float(r["aggregate_request_kw"]) for r in fleet_rows]
    setpoint = [float(r["aggregate_setpoint_kw"]) for r in fleet_rows]

    plt.figure(figsize=(9, 5))
    interval_fill(steps, p_min, p_max, DT, alpha=0.2,
                     label="Aggregated feasible flexibility")
    interval_step(steps, p_min, DT, linestyle="--", label="Aggregate P_min")
    interval_step(steps, p_max, DT, linestyle="--", label="Aggregate P_max")
    interval_step(steps, request, DT, marker="o", label="Aggregate request")
    interval_step(steps, setpoint, DT, marker="s", label="Aggregate setpoint")
    plt.axhline(0, linewidth=0.8)
    format_time_axis(steps, DT)
    plt.ylabel("Power [kW]")
    plt.title("Mixed-DER Aggregated Flexibility")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "mixed_aggregate_flexibility.png", dpi=220)
    plt.close()

    grouped = defaultdict(list)
    for row in der_rows:
        grouped[row["der_id"]].append(row)

    plt.figure(figsize=(9, 5))
    for der_id, rows in grouped.items():
        rows = sorted(rows, key=lambda r: int(r["step"]))
        x = [0] + [(int(r["step"]) + 1) * DT for r in rows]
        y = [float(rows[0]["soc_before"]) * 100] + [
            float(r["soc_after"]) * 100 for r in rows
        ]
        plt.plot(x, y, marker="o", label=der_id)
    format_time_axis(steps, DT)
    plt.ylabel("SOC [%]")
    plt.title("SOC of Stationary Batteries and EVs")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "mixed_der_soc.png", dpi=220)
    plt.close()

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
    plt.title("Disaggregated Setpoints Across Mixed DERs")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "mixed_der_setpoints.png", dpi=220)
    plt.close()

    ev_rows = [r for r in der_rows if r["der_type"] == "ev"]
    ev_grouped = defaultdict(list)
    for row in ev_rows:
        ev_grouped[row["der_id"]].append(row)

    plt.figure(figsize=(9, 4.5))
    for idx, (der_id, rows) in enumerate(sorted(ev_grouped.items())):
        rows = sorted(rows, key=lambda r: int(r["step"]))
        steps_ev = [int(r["step"]) * DT for r in rows]
        available = [
            idx + (0.25 if r["available"].lower() == "true" else -0.25)
            for r in rows
        ]
        interval_step(steps_ev, available, DT, marker="o", label=der_id)
    format_time_axis(steps, DT)
    plt.ylabel("Connection state")
    plt.title("EV Connection Availability")
    tick_positions = [idx + offset for idx in range(len(ev_grouped)) for offset in (-0.25, 0.25)]
    tick_labels = [f"{der_id} {state}" for der_id in sorted(ev_grouped) for state in ("disconnected", "connected")]
    plt.yticks(tick_positions, tick_labels)
    plt.ylim(-0.5, len(ev_grouped)-0.5)
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS_DIR / "ev_availability.png", dpi=220)
    plt.close()

    print("Plots created:")
    for name in [
        "mixed_aggregate_flexibility.png",
        "mixed_der_soc.png",
        "mixed_der_setpoints.png",
        "ev_availability.png",
    ]:
        print(f"- {RESULTS_DIR / name}")


if __name__ == "__main__":
    main()
