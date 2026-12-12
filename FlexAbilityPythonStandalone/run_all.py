"""Run the standalone functional tests and reproducible example simulations."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
TESTS = (
    "tests.py", "tests_multi_battery.py", "tests_mixed_der.py",
    "tests_all_der.py", "tests_baseline.py",
)
EXAMPLES = (
    ("battery_usecase.py", "plot_results.py"),
    ("multi_battery_usecase.py", "plot_multi_battery_results.py"),
    ("mixed_der_usecase.py", "plot_mixed_der_results.py"),
    ("all_der_usecase.py", "plot_all_der_results.py"),
)


def run(script):
    print(f"\n=== {script} ===", flush=True)
    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    subprocess.run([sys.executable, str(ROOT / script)], cwd=ROOT,
                   env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tests-only", action="store_true",
                      help="Run functional tests without simulations or plots.")
    mode.add_argument("--no-plots", action="store_true",
                      help="Run tests and simulations without Matplotlib.")
    args = parser.parse_args()

    for script in TESTS:
        run(script)

    if not args.tests_only:
        for simulation, plot in EXAMPLES:
            run(simulation)
            if not args.no_plots:
                run(plot)

    print("\nAll requested checks and examples completed successfully.")


if __name__ == "__main__":
    main()
