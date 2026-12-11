"""The copy_buses parameter is read the same way as in the PyPSA wrapper."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
for path in ("pandapowerWrapper", "PythonBaseWrapper/src/logic", "PythonBaseWrapper/src/communication"):
    sys.path.insert(0, str(ROOT / path))
from pandapowerApi import pandapowerAPI

# A - B - C, slack at A
NETWORK = {
    "bus": [{"name": name, "vn_kv": 20} for name in "ABC"],
    "ext_grid": [{"bus": 0}],
    "line": [{"from_bus": a, "to_bus": b, "length_km": 1, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.1}
             for a, b in ((0, 1), (1, 2))],
    "load": [{"bus": 2, "p_mw": 1}],
}


class Producer:
    def __init__(self):
        self.topics = []

    def create_topics(self, topics):
        self.topics = topics


def init_api(parameters):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "net.json"
        path.write_text(json.dumps(NETWORK))
        api = pandapowerAPI(str(path), None, None, Producer(), "sce", [], "pp0", parameters=parameters)
        api.init([])
    return api


class CopyBusesTest(unittest.TestCase):
    def test_separator_with_or_without_space(self):
        for copy_buses in ("B, C", "B,C", " B ,C "):
            with self.subTest(copy_buses=copy_buses):
                api = init_api({"copy_buses": copy_buses})
                self.assertEqual(api.buses_at_cut, ["B", "C"])
                self.assertEqual(len(api.network.sgen), 2)

    def test_missing_or_empty_copy_buses_couples_nothing(self):
        for parameters in (None, [], {}, {"copy_buses": ""}):
            with self.subTest(parameters=parameters):
                api = init_api(parameters)
                self.assertEqual(api.buses_at_cut, [])
                self.assertEqual(api.producer.topics, [])
                self.assertEqual(len(api.network.sgen), 0)


if __name__ == "__main__":
    unittest.main()
