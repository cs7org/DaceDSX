#!/usr/bin/env python3
"""Replay the PV and battery scenario and compare its workbooks with expected/."""

import argparse
from contextlib import contextmanager, suppress
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from zipfile import BadZipFile

from confluent_kafka import Consumer, ConsumerGroupTopicPartitions, TopicPartition
from confluent_kafka.admin import AdminClient
import pandas as pd


FIXTURE = Path(__file__).resolve().parent
ROOT = FIXTURE.parents[2]
TARGET = ROOT / "SimService" / "target"
BROKER = "localhost:9092"
SCENARIO_TOPIC = "orchestration.simulation"
STATUS_TOPIC = f"{SCENARIO_TOPIC}.status"
TABLES = {
    "PW1_bus": ("PW1", "Bus", ("v_mag", "v_ang", "p", "q")),
    "PW1_line": ("PW1", "Line", ("p0", "q1")),
    **{pv: (pv, "PV", ("p_ac",)) for pv in ("PV", "PV2", "PV3", "PV4")},
    "Battery": ("Battery", "Battery", ("requested_power", "power", "current", "voltage", "soc")),
}


def compare_results(results):
    errors = []
    for name, (instance, sheet, measurements) in TABLES.items():
        expected = pd.read_csv(FIXTURE / "expected" / f"{name}.csv",
                               float_precision="round_trip", keep_default_na=False)
        workbook = results / instance / "results.xlsx"
        label = f"{instance}/results.xlsx [{sheet}]"
        try:
            actual = pd.read_excel(workbook, sheet_name=sheet, keep_default_na=False)
        except (OSError, ValueError, BadZipFile) as exc:
            errors.append(f"{label}: {exc}")
            continue
        if list(actual.columns) != list(expected.columns) or len(actual) != len(expected):
            errors.append(f"{label}: expected {expected.shape[0]} rows and columns "
                          f"{list(expected.columns)}, got {actual.shape[0]} rows and columns "
                          f"{list(actual.columns)}")
            continue
        if sheet == "PV":
            actual["time"] = pd.to_datetime(actual["time"], errors="coerce")
            expected["time"] = pd.to_datetime(expected["time"])

        for column in expected.columns:
            pairs = zip(actual[column], expected[column], strict=True)
            for row, (received, reference) in enumerate(pairs, start=2):
                matches = received == reference
                if column in measurements:
                    try:
                        matches = math.isclose(float(received), float(reference), rel_tol=1e-6, abs_tol=1e-8)
                    except (TypeError, ValueError):
                        matches = False
                if not matches:
                    errors.append(f"{label}, row {row}, column {column}: "
                                  f"expected {reference!r}, got {received!r}")
                    break

    if errors:
        raise RuntimeError("\n".join(errors))
    print(f"Matched {len(TABLES)} reference tables in {results}", flush=True)


def verify_inputs():
    provenance = json.loads((FIXTURE / "provenance.json").read_text())
    for name, checksum in provenance["resources"].items():
        with (ROOT / name).open("rb") as resource:
            actual = hashlib.file_digest(resource, "sha256").hexdigest()
        if f"sha256:{actual}" != checksum:
            raise RuntimeError(f"Network input checksum mismatch: {name}")


def write_config(directory, artifacts, timeout):
    overrides = {
        "executor": "process",
        "kafkaBroker": BROKER,
        "schemaRegistry": "http://localhost:8081",
        "rootDir": f"{ROOT / '_data'}/",
        "definitionDirectory": ROOT / "_data",
        "resourceDir": ROOT / "_data" / "resources",
        "executablesRoot": ROOT / "_data" / "executables",
        "logDir": artifacts / "wrappers",
        "requestMaxAge": 120_000,
        "scenarioMaxAge": timeout * 1000,
    }
    template = (ROOT / "SimService" / "config.properties").read_text().splitlines()
    lines = [line for line in template if line.split("=", 1)[0].strip() not in overrides]
    lines.extend(f"{key}={value}" for key, value in overrides.items())
    (directory / "config.properties").write_text("\n".join(lines) + "\n")
    (artifacts / "wrappers").mkdir(exist_ok=True)


@contextmanager
def java_process(jar, log, *args):
    # Wrapper launch scripts invoke python3, so use the same environment as this runner.
    env = os.environ.copy()
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env['PATH']}"
    with log.open("w") as stream:
        process = subprocess.Popen(["java", "-jar", str(jar), *map(str, args)],
                                   cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            yield process
        finally:
            # A timed-out worker can leave wrapper processes in its process group.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def scenario_consumer_groups(admin):
    result = admin.list_consumer_groups(request_timeout=5).result(timeout=6)
    if result.errors:
        raise RuntimeError(f"Could not list Kafka consumer groups: {result.errors}")
    return [group.group_id for group in result.valid
            if group.state.name == "STABLE" and re.fullmatch(r"sce[0-9]+", group.group_id)]


def wait_for_worker(worker, admin, log):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if worker.poll() is not None:
            raise RuntimeError(f"SimService exited during startup. See {log}")
        for group in scenario_consumer_groups(admin):
            # A committed position proves the new latest-offset consumer has polled the request topic.
            partition = TopicPartition(SCENARIO_TOPIC, 0)
            request = ConsumerGroupTopicPartitions(group, [partition])
            offsets = admin.list_consumer_group_offsets([request], request_timeout=5)[group].result(timeout=6)
            if any(part.error is None and part.offset >= 0 for part in offsets.topic_partitions):
                return
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for SimService's Kafka consumer. See {log}")


def wait_for_result(worker, submitter, scenario_id, timeout):
    consumer = Consumer({"bootstrap.servers": BROKER, "group.id": f"verify-{scenario_id}",
                         "auto.offset.reset": "earliest", "enable.auto.commit": False})
    consumer.subscribe([STATUS_TOPIC])
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if worker.poll() is not None:
                raise RuntimeError("SimService exited before reporting a terminal result")
            if submitter.poll() not in (None, 0):
                raise RuntimeError(f"Scenario submission exited with code {submitter.returncode}")
            record = consumer.poll(1)
            if record is None or record.error() or record.value() is None:
                continue
            status = record.value().decode().partition(" | ")[2]
            if status == f"{scenario_id} was terminated.":
                if submitter.wait(timeout=30):
                    raise RuntimeError(f"Scenario submission exited with code {submitter.returncode}")
                return
            failed = status.startswith(f"{scenario_id} was terminated. Failed instances:")
            if failed or status == f"Failed to add {scenario_id} to pool!":
                raise RuntimeError(status)
        raise RuntimeError(f"No terminal SimService status for {scenario_id} after {timeout} seconds")
    finally:
        consumer.close()


def run_regression(artifacts, timeout):
    verify_inputs()
    jars = ("SimService-0.1-jar-with-dependencies.jar", "SendScenarioObject.jar")
    for name in jars:
        if not (TARGET / name).is_file():
            raise RuntimeError(f"Build SimService with mvn package first. Missing {TARGET / name}")

    admin = AdminClient({"bootstrap.servers": BROKER})
    if scenario_consumer_groups(admin):
        raise RuntimeError("Stop the existing SimService worker on this test broker before running the regression")

    artifacts.mkdir(parents=True, exist_ok=True)
    scenario = json.loads((FIXTURE / "scenario.json").read_text())
    scenario_id = f"{scenario['scenarioID']}_{uuid4().hex[:12]}"
    scenario["scenarioID"] = scenario_id
    scenario_file = artifacts / "scenario.json"
    scenario_file.write_text(json.dumps(scenario, indent=2) + "\n")
    results = ROOT / "_data" / "results" / scenario_id
    worker_log = artifacts / "simservice.log"
    submit_log = artifacts / "submit.log"
    print(f"Running {scenario_id}. Logs and results: {artifacts}", flush=True)

    try:
        # Config.readConfig locates the file beside each JAR. Keep the user's config untouched.
        with tempfile.TemporaryDirectory(prefix="pv-regression-", dir=TARGET) as temporary:
            directory = Path(temporary)
            for name in jars:
                os.link(TARGET / name, directory / name)
            write_config(directory, artifacts, timeout)
            with java_process(directory / jars[0], worker_log) as worker:
                wait_for_worker(worker, admin, worker_log)
                with java_process(directory / jars[1], submit_log, scenario_file) as submitter:
                    wait_for_result(worker, submitter, scenario_id, timeout)
        compare_results(results)
    finally:
        if results.is_dir():
            shutil.copytree(results, artifacts / scenario_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=TARGET / "pv-battery-regression")
    parser.add_argument("--timeout", type=int, default=600, help="Scenario timeout in seconds")
    parser.add_argument("--compare-only", type=Path, metavar="RESULTS",
                        help="Check an existing scenario result directory without starting SimService")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        if args.compare_only:
            compare_results(args.compare_only)
        else:
            run_regression(args.artifacts.resolve(), args.timeout)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"PV and battery regression failed: {exc}")


if __name__ == "__main__":
    main()
