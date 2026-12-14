"""A power flow that fails ends the run as failed instead of publishing the results of the step before."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import pandapower as pp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "PythonBaseWrapper/tests"))
import kafka_stub  # noqa: F401  confluent_kafka is not needed here
sys.path.insert(0, str(ROOT / "pandapowerWrapper"))
from pandapowerApi import pandapowerAPI

# 10 GW behind 100 km of 20 kV line has no solution
NETWORK = {
    "bus": [{"name": name, "vn_kv": 20} for name in "AB"],
    "ext_grid": [{"bus": 0}],
    "line": [{"from_bus": 0, "to_bus": 1, "length_km": 100, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.1}],
    "load": [{"bus": 1, "p_mw": 10000}],
}


def import_wrapper():
    """pandapowerWrapper reads config.properties from the working directory on import"""
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as directory:
        template = ROOT / "pandapowerWrapper/config.properties.template"
        (Path(directory) / "config.properties").write_text(template.read_text())
        os.chdir(directory)
        try:
            import pandapowerWrapper
        finally:
            os.chdir(cwd)
    return pandapowerWrapper


class TimeSync:
    currentLocalTime = 0
    inferedTopics = []
    left = False

    def timeAdvance(self, step):
        self.currentLocalTime += step

    def leaveTiming(self):
        self.left = True


class FailingApi:
    """Stands in for pandapowerAPI, the power flow fails where `fails` says"""
    fails = "step"

    def __init__(self, *args, **kwargs):
        self.calls = []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name == self.fails:
                raise pp.LoadflowNotConverged("no solution")
        return call


class StepFailureTest(unittest.TestCase):
    def test_api_step_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "net.json"
            path.write_text(json.dumps(NETWORK))
            api = pandapowerAPI(str(path), None, None, mock.Mock(), "sce", [], "pp0")
            api.init([])
        with self.assertRaises(pp.LoadflowNotConverged):
            api.step(0)

    def run_wrapper(self, fails):
        module = import_wrapper()
        wrapper = module.pandapowerWrapper("sce", "pp0")
        wrapper.statusProducer = mock.Mock()
        wrapper.sim = {"stepLength": 1000}
        wrapper.sce = {"simulationEnd": 3000}
        wrapper.network = "file:///net.json"
        wrapper.responsibility, wrapper.observers = [], []
        wrapper.timeSync = TimeSync()
        FailingApi.fails = fails
        with mock.patch.multiple(module, pandapowerAPI=FailingApi, KafkaConsumer=mock.Mock(),
                                 save_scenario=mock.Mock()):
            with self.assertRaises(pp.LoadflowNotConverged):
                wrapper.run()
        # whatever fails, the other instances must not wait for this one
        self.assertTrue(wrapper.timeSync.left)
        wrapper.consumer.stop.assert_called_once()
        status = [call.args[1] for call in wrapper.statusProducer.produce.call_args_list]
        return wrapper.api.calls, status

    def test_wrapper_stops_after_failed_step(self):
        calls, status = self.run_wrapper("step")
        self.assertEqual(calls, ["init", "prepareStep", "step", "write_results", "destroy"])
        # SendScenarioObject ends on "<instanceID>: failed", a run without it never ends there
        self.assertEqual(status, ["pp0: simulating", "pp0: failed"])

    def test_wrapper_stops_after_failed_power_flow_in_poststep(self):
        calls, status = self.run_wrapper("postStep")
        self.assertEqual(calls, ["init", "prepareStep", "step", "processStep", "postStep", "write_results", "destroy"])
        self.assertEqual(status, ["pp0: simulating", "pp0: failed"])

    def test_wrapper_leaves_the_time_sync_when_the_export_fails(self):
        calls, status = self.run_wrapper("write_results")
        self.assertEqual(calls[-1], "write_results")


if __name__ == "__main__":
    unittest.main()
