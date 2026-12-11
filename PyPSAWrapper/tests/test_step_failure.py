"""A power flow that does not converge ends the run as failed instead of publishing its result."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "PythonBaseWrapper/tests"))
import kafka_stub  # noqa: F401  confluent_kafka is not needed here
sys.path.insert(0, str(ROOT / "PyPSAWrapper"))
from PyPSAApi import PyPSAAPI


def import_wrapper():
    """PyPSAWrapper reads config.properties from the working directory on import"""
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as directory:
        template = ROOT / "PyPSAWrapper/config.properties.template"
        (Path(directory) / "config.properties").write_text(template.read_text())
        os.chdir(directory)
        try:
            import PyPSAWrapper
        finally:
            os.chdir(cwd)
    return PyPSAWrapper


class TimeSync:
    currentLocalTime = 0
    inferedTopics = []
    left = False

    def timeAdvance(self, step):
        self.currentLocalTime += step

    def leaveTiming(self):
        self.left = True


class FailingApi:
    """Stands in for PyPSAAPI, the power flow fails where `fails` says"""
    fails = "step"

    def __init__(self, *args, **kwargs):
        self.calls = []

    def __getattr__(self, name):
        def call(*args):
            self.calls.append(name)
            if name == self.fails:
                raise RuntimeError("power flow did not converge")
        return call


def minimal_api():
    api = PyPSAAPI(str(ROOT / "_data/resources/minimal_network.hdf5"), None, None, None,
                   "minimal_network_", [], "PyPSAWrapper0", step_length=0.001, simulationEnd=2)
    api.init([])
    return api


def pf_result(error):
    """What network.pf returns when it stops with this residual before reaching x_tol"""
    return {"converged": pd.DataFrame([[False]]), "error": pd.DataFrame([[error]])}


class StepFailureTest(unittest.TestCase):
    def test_api_step_raises(self):
        api = minimal_api()
        api.step(0)
        # no solution for a thousand times the load
        api.network.loads["p_set"] *= 1000
        with self.assertRaises(RuntimeError):
            api.step(0)

    def test_residual_decides_not_the_tolerance_of_the_solver(self):
        api = minimal_api()
        # stopped just short of x_tol=1e-11: a usable result
        with mock.patch.object(api.network, "pf", return_value=pf_result(1.8e-11)):
            api.step(0)
        for error in (1e-3, float("nan")):
            with self.subTest(error=error), mock.patch.object(api.network, "pf", return_value=pf_result(error)):
                with self.assertRaises(RuntimeError):
                    api.step(0)

    def run_wrapper(self, fails):
        module = import_wrapper()
        wrapper = module.PyPSAWrapper("sce", "pypsa0")
        wrapper.statusProducer = mock.Mock()
        wrapper.sim = {"stepLength": 1000}
        wrapper.sce = {"simulationEnd": 3000}
        wrapper.network = "file:///net.hdf5"
        wrapper.responsibility, wrapper.observers = [], []
        wrapper.timeSync = TimeSync()
        FailingApi.fails = fails
        with mock.patch.multiple(module, PyPSAAPI=FailingApi, KafkaConsumer=mock.Mock(),
                                 save_scenario=mock.Mock()):
            with self.assertRaises(RuntimeError):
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
        self.assertEqual(status, ["pypsa0: simulating", "pypsa0: failed"])

    def test_wrapper_stops_after_failed_power_flow_in_poststep(self):
        calls, status = self.run_wrapper("postStep")
        self.assertEqual(calls, ["init", "prepareStep", "step", "processStep", "postStep", "write_results", "destroy"])
        self.assertEqual(status, ["pypsa0: simulating", "pypsa0: failed"])

    def test_wrapper_leaves_the_time_sync_when_the_export_fails(self):
        calls, status = self.run_wrapper("write_results")
        self.assertEqual(calls[-1], "write_results")


if __name__ == "__main__":
    unittest.main()
