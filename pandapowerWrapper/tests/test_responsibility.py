"""init with a list of responsibilities: the buses next to a foreign bus are the copy buses."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for path in ("pandapowerWrapper", "PythonBaseWrapper/src/logic", "PythonBaseWrapper/src/communication"):
    sys.path.insert(0, str(ROOT / path))
from pandapowerApi import pandapowerAPI

# A - B - C - D and B - D, slack at A
NETWORK = {
    "bus": [{"name": name, "vn_kv": 20} for name in "ABCD"],
    "ext_grid": [{"bus": 0}],
    "line": [{"from_bus": a, "to_bus": b, "length_km": 1, "r_ohm_per_km": 0.1, "x_ohm_per_km": 0.1}
             for a, b in ((0, 1), (1, 2), (2, 3), (1, 3))],
    "load": [{"bus": 3, "p_mw": 1}],
}
# the two parts share the copy bus B
PARTS = {"pp0": ["A", "B"], "pp1": ["B", "C", "D"]}


def init_api(instance):
    peers = {peer: set(buses) for peer, buses in PARTS.items() if peer != instance}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "net.json"
        path.write_text(json.dumps(NETWORK))
        api = pandapowerAPI(str(path), None, mock.Mock(), mock.Mock(), "sce", [], instance, peers=peers)
        api.init(PARTS[instance])
    return api


class ResponsibilityTest(unittest.TestCase):
    def test_only_the_bus_at_the_cut_is_coupled(self):
        api = init_api("pp0")
        # B borders C and D, A has no foreign neighbour
        self.assertEqual(api.buses_at_cut, ["B"])
        self.assertEqual(list(api.network.bus.name), ["A", "B"])
        self.assertEqual(list(api.network.sgen.name), [api.interface_sgen_name(api.buses["B"])])

    def test_both_parts_exchange_the_copy_bus_and_can_be_solved(self):
        left, right = init_api("pp0"), init_api("pp1")
        self.assertEqual(left.ghost_topics, [right.get_topic("B")])
        self.assertEqual(right.ghost_topics, [left.get_topic("B")])
        left.consumer.subscribe.assert_called_once_with(left.ghost_topics)
        right.consumer.subscribe.assert_called_once_with(right.ghost_topics)
        # the right part lost the ext_grid at A, B takes its place
        self.assertEqual(list(right.network.ext_grid.bus), [right.buses["B"]])
        for api in (left, right):
            api.step(0)
            self.assertTrue(api.network.converged)


if __name__ == "__main__":
    unittest.main()
