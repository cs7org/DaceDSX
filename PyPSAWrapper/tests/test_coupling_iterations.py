import unittest
from unittest import mock

from test_minimal_network import make_api


class CouplingIterationsTest(unittest.TestCase):

    def test_post_step_recalculates_for_each_boundary_change(self):
        bus = "My bus 1"
        api = make_api({"copy_buses": bus})
        api.producer = mock.Mock()
        api.consumer = mock.Mock()
        api.timeSync = mock.Mock(currentLocalTime=1)
        api.peers = {"peer": {bus}}

        api.init([])
        api.network.generators.at["My gen", "control"] = "Slack"
        api.step(0)

        msgs = []
        for p, q in ((1.0, 0.0), (1.0, 0.5)):
            msg = mock.Mock()
            msg.topic.return_value = api.get_peer_topic("peer", bus)
            msg.value.return_value = {
                "name": bus, "control": "Slack",
                "p": str(p), "q": str(q),
                "v_mag_pu": "1.0", "v_ang": "0.0"}
            msgs.append(msg)

        with mock.patch("PyPSAApi.collectPeerMsgs",
                        side_effect=[[msgs[0]], [msgs[0]], [msgs[1]], []]) as collect, \
                mock.patch.object(api, "step", wraps=api.step) as step:
            api.postStep(0)

        self.assertEqual(step.call_args_list, [mock.call(0), mock.call(0)])
        self.assertEqual(api.timeSync.timeAdvance.call_args_list, [mock.call(0), mock.call(0)])
        self.assertEqual(collect.call_count, 4)
        published = [(float(call.args[1]["p"]), float(call.args[1]["q"]))
                    for call in api.producer.produce.call_args_list]
        self.assertEqual(published, [(-1.0, 0.0), (-1.0, -0.5)])

    def test_coupling_retains_power_from_unchanged_peers(self):
        bus = "My bus 1"
        api = make_api({"copy_buses": bus})
        api.producer = mock.Mock()
        api.consumer = mock.Mock()
        api.timeSync = mock.Mock(currentLocalTime=1)
        api.peers = {"peer_a": {bus}, "peer_b": {bus}}

        api.init([])
        api.network.generators.at["My gen", "control"] = "Slack"
        api.step(0)

        msgs = []
        for peer, p, q in (
            ("peer_a", 1.0, 0.25),
            ("peer_b", 2.0, 0.5),
            ("peer_a", 1.5, 0.25)):
            msg = mock.Mock()
            msg.topic.return_value = api.get_peer_topic(peer, bus)
            msg.value.return_value = {
                "name": bus, "control": "Slack",
                "p": str(p), "q": str(q),
                "v_mag_pu": "1.0", "v_ang": "0.0"}
            msgs.append(msg)

        with mock.patch("PyPSAApi.collectPeerMsgs",
                        side_effect=[[msgs[0], msgs[1]], [msgs[2]], []]):
            api.postStep(0)

        published = [(float(call.args[1]["p"]), float(call.args[1]["q"]))
                    for call in api.producer.produce.call_args_list]
        self.assertEqual(published, [(-3.0, -0.75), (-3.5, -0.75)])


if __name__ == "__main__":
    unittest.main()