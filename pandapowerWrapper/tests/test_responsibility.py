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
from pandapowerApi import pandapowerAPI, COUPLING_TOL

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

    def test_post_step_recalculates_only_when_boundary_values_change(self):
        left, right = init_api("pp0"), init_api("pp1")
        left.timeSync = mock.Mock(currentLocalTime=2000)
        for api in (left, right):
            api.step(1)

        msg = mock.Mock()
        msg.topic.return_value = right.get_topic("B")
        msg.value.return_value = right.get_bus("B", 1)

        with mock.patch("pandapowerApi.collectPeerMsgs", side_effect=[[msg], [msg], []]) as collect, \
            mock.patch.object(left, "step", wraps=left.step) as step:
            left.postStep(1)

        left.timeSync.timeAdvance.assert_called_once_with(0)
        step.assert_called_once_with(1)
        left.producer.produce.assert_called_once()
        self.assertEqual(collect.call_count, 3)

        p = right.network.res_ext_grid.p_mw.iloc[0]
        q = right.network.res_ext_grid.q_mvar.iloc[0]
        topic, value = left.producer.produce.call_args.args

        self.assertEqual(topic, left.get_topic("B"))
        self.assertAlmostEqual(float(value["p"]), -p)
        self.assertAlmostEqual(float(value["q"]), -q)
        self.assertEqual(left.producer.produce.call_args.kwargs["timestamp"], 2000)

    def test_slack_interface_prefers_non_slack_peer_voltage(self):
        left = init_api("pp0")

        gen = left.network.sgen.index[0]
        left.network.sgen.at[gen, "p_mw"] = -1.0
        left.network.sgen.at[gen, "q_mvar"] = -0.2
        left.step(1)

        pq_msg = mock.Mock()
        pq_msg.value.return_value = left.get_bus("B", 1)
        slack_msg = mock.Mock()
        slack_msg.value.return_value = {"name": "B", "control": "Slack", "v_mag_pu": "1.02", "v_ang": "2.0"}

        for msgs in ([slack_msg, pq_msg], [pq_msg, slack_msg]):
            with self.subTest(slack_first=msgs[0] is slack_msg):
                right = init_api("pp1")
                self.assertTrue(right.apply_peer_values(msgs))
                bus = left.buses["B"]
                self.assertAlmostEqual(right.network.ext_grid.vm_pu.iloc[0], left.network.res_bus.vm_pu[bus])
                self.assertAlmostEqual(right.network.ext_grid.va_degree.iloc[0], left.network.res_bus.va_degree[bus])

    def test_boundary_values_change_only_above_tolerance(self):
        tol = COUPLING_TOL
        for p, q, should_change in (
            (tol / 2, 0, False),
            (tol, 0, False),
            (2 * tol, 0, True),
            (0, -2 * tol, True),):
            with self.subTest(p=p, q=q):
                api = init_api("pp0")
                msg = mock.Mock()
                msg.value.return_value = {"name": "B", "p": str(p), "q": str(q)}
                self.assertEqual(api.apply_peer_values([msg]), should_change)
                expected_setpoints = (-p, -q) if should_change else (0, 0)
                self.assertEqual((api.network.sgen.p_mw.iloc[0], api.network.sgen.q_mvar.iloc[0]), expected_setpoints)

if __name__ == "__main__":
    unittest.main()
