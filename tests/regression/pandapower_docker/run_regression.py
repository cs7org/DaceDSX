#!/usr/bin/env python3
"""Build both images and replay a two-step process-mode reference through Compose.

Run from the checkout with Docker, Compose v2 and this directory's requirements.txt.
The test uses a fresh Compose project and needs free host ports 9092 and 8081.
The CSVs were exported from an executor=process run with pandapower 3.1.2 and
only examples/network.json staged, without adjacent load or generator profiles.
"""

import argparse
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
from uuid import uuid4

from confluent_kafka import Consumer
from openpyxl import load_workbook


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPOSE = ["docker-compose"] if shutil.which("docker-compose") else ["docker", "compose"]


def compare(workbook):
    book = load_workbook(workbook, read_only=True, data_only=True)
    try:
        for sheet in ("Bus", "Line"):
            rows = book[sheet].values
            with (HERE / "expected" / f"{sheet}.csv").open() as source:
                reference = csv.reader(source)
                columns = next(reference)
                if tuple(columns) != next(rows):
                    raise ValueError(f"{sheet}: unexpected columns")
                for i, (actual, expected) in enumerate(zip(rows, reference, strict=True), 2):
                    for column, value, target in zip(columns, actual, expected, strict=True):
                        if column == "name":
                            matches = value == target
                        elif column in ("time", "line", "bus"):
                            matches = value == int(target)
                        else:
                            matches = math.isclose(value, float(target), rel_tol=1e-6, abs_tol=1e-8)
                        if not matches:
                            raise ValueError(f"{sheet} row {i} {column}: got {value}, expected {target}")
    finally:
        book.close()


def wait_for_termination(scenario_id, timeout):
    # The sender sees "finished" before pandapower writes its workbook. Wait for SimService too.
    consumer = Consumer({"bootstrap.servers": "127.0.0.1:9092", "group.id": scenario_id,
                         "auto.offset.reset": "earliest", "enable.auto.commit": False})
    try:
        consumer.subscribe(["orchestration.simulation.status"])
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            record = consumer.poll(1)
            if record is None or record.error() or not record.value():
                continue
            status = record.value().decode().partition(" | ")[2]
            if status == f"{scenario_id} was terminated.":
                return
            if scenario_id in status and "Failed" in status:
                raise RuntimeError(status)
        raise TimeoutError(f"Missing terminal status for {scenario_id}")
    finally:
        consumer.close()


def run(build):
    token = uuid4().hex[:12]
    project = f"dacedsxtest{token}"
    scenario = json.loads((HERE / "scenario.json").read_text())
    scenario_id = scenario["scenarioID"] + "_" + token
    scenario["scenarioID"] = scenario_id
    instance = scenario["buildingBlocks"][0]["instanceID"]
    data = ROOT / "SimService" / "target" / "pandapower-docker" / token
    print(f"Testing {scenario_id}. Diagnostics and results in {data}", flush=True)
    for folder in ("components", "connectors", "domains", "layers"):
        shutil.copytree(ROOT / "_data" / folder, data / folder)
    inputs = data / "resources" / "pandapower-test"
    inputs.mkdir(parents=True)
    shutil.copyfile(ROOT / "pandapowerWrapper/examples/network.json", inputs / "network.json")
    (data / "logs").mkdir()
    (data / "scenario.json").write_text(json.dumps(scenario, indent=2))

    env = dict(os.environ, DACEDSX_DATA_ROOT=str(data), DACEDSX_USER=f"{os.getuid()}:{os.getgid()}",
               DOCKER_GID=str(Path("/var/run/docker.sock").stat().st_gid))
    compose = [*COMPOSE, "-p", project, "--profile", "simulation"]
    sender = f"{project}-sender"

    def command(*args, **kwargs):
        return subprocess.run(args, cwd=ROOT, env=env, text=True, **kwargs)

    if build:
        command("docker", "build", "-t", "dacedsx/pandapower:local", "-f",
                "pandapowerWrapper/Dockerfile", ".", check=True, timeout=900)
        command(*compose, "build", "simservice", check=True, timeout=1200)

    def remaining_jobs():
        return command("docker", "ps", "-aq", "--filter", f"label=dacedsx.scenario={scenario_id}",
                       capture_output=True, check=True, timeout=10).stdout.split()

    try:
        command(*compose, "up", "--no-build", "-d", "--wait", "--wait-timeout", "180",
                check=True, timeout=300)
        with (data / "submit.log").open("w") as log:
            command(*compose, "run", "--rm", "--name", sender, "-T", "--no-deps", "submit", "/data/scenario.json",
                    stdout=log, stderr=subprocess.STDOUT, check=True, timeout=150)
        wait_for_termination(scenario_id, 45)
        worker = command(*compose, "logs", "--no-color", "simservice", capture_output=True,
                         check=True, timeout=15).stdout
        if f"Started Docker wrapper {scenario_id}/{instance} container=" not in worker:
            raise RuntimeError("SimService did not report starting the requested Docker job")
        if remaining_jobs():
            raise RuntimeError("SimService left a wrapper container behind")
        log = data / "logs" / scenario_id / f"{instance}.run.log"
        if not log.is_file() or f"{instance}: finished" not in log.read_text():
            raise RuntimeError("Missing Docker wrapper completion log")
        results = data / "results" / scenario_id
        if json.loads((results / "scenario.json").read_text())["scenarioID"] != scenario_id:
            raise ValueError("Unexpected scenario ID in saved results")
        compare(results / instance / "results.xlsx")
        print("Matched the process-mode Bus and Line tables. Wrapper container removed.", flush=True)
    finally:
        try:
            with (data / "compose.log").open("w") as log:
                command(*compose, "logs", "--no-color", stdout=log, stderr=subprocess.STDOUT, timeout=30)
            # A timed-out Compose client can leave its one-off container running.
            command("docker", "rm", "-f", sender, capture_output=True, timeout=15)
            command(*compose, "stop", "simservice", timeout=40)
            for job in remaining_jobs():
                command("docker", "rm", "-f", job, timeout=15)
        finally:
            command(*compose, "down", "--volumes", "--remove-orphans", check=True, timeout=90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-build", action="store_true", help="Use the local images already built")
    run(not parser.parse_args().no_build)
