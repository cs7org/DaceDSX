import unittest
from unittest import mock
from math import degrees

from test_minimal_network import make_api


class BoundaryValuesTest(unittest.TestCase):

    def test_boundary_values_are_published_at_each_timestep(self):
        api = make_api()
        network = api.network
        api.producer = mock.Mock()
        api.timeSync = mock.Mock()

        network.set_snapshots([1, 2])
        api.snapshots = network.snapshots

        network.add("Bus", "A", v_nom=20)
        network.add("Bus", "B", v_nom=20)
        network.add("Line", "AB", bus0="A", bus1="B", r=0.1, x=0.2)
        network.add("Generator", "A_gen", bus="A", control="Slack")
        network.add("Generator", "local_gen", bus="B", control="PQ", p_set=0.1, q_set=0.05)
        network.add("Generator", "B_gen", bus="B", control="PQ")
        network.add("Load", "load", bus="B", p_set=1.0, q_set=0.3)

        api.buses_at_cut = ["B"]
        expected_topic = f"provision.simulation.{api.scenarioID}.energy.Bus.{api.instanceID}.B"

        for step, p, q in ((0, 0.4, 0.1), (1, 0.7, 0.2)):
            with self.subTest(step=step):
                api.timeSync.currentLocalTime = (step + 1) * 1000
                network.generators.at["B_gen", "p_set"] = p
                network.generators.at["B_gen", "q_set"] = q
                api.producer.produce.reset_mock()

                api.step(step)
                api.processStep(step)

                api.producer.produce.assert_called_once()
                topic, value = api.producer.produce.call_args.args
                snapshot = network.snapshots[step]

                self.assertEqual(topic, expected_topic)
                self.assertEqual(value["name"], "B")
                self.assertEqual(value["control"], "PQ")
                self.assertAlmostEqual(float(value["p"]), p)
                self.assertAlmostEqual(float(value["q"]), q)
                self.assertAlmostEqual(float(value["v_mag_pu"]), network.buses_t.v_mag_pu.at[snapshot, "B"])
                self.assertAlmostEqual(float(value["v_ang"]), degrees(network.buses_t.v_ang.at[snapshot, "B"]))
                self.assertEqual(api.producer.produce.call_args.kwargs["timestamp"], (step + 1) * 1000)

    def test_boundary_power_combines_peer_values_per_bus(self):
        api = make_api()
        network = api.network

        for bus in ("B", "C"):
            network.add("Bus", bus, v_nom=20)
            network.add("Generator", bus + "_gen", bus=bus, control="PQ")

        api.buses_at_cut = ["B", "C"]

        msgs = []
        for bus, p, q in (("B", 1.5, 0.4), ("B", -0.5, 0.1), ("C", 2.0, 0.3)):
            msg = mock.Mock()
            msg.value.return_value = {
                "name": bus, "control": "Slack",
                "p": str(p), "q": str(q),
                "v_mag_pu": "1.0", "v_ang": "0.0"}
            msgs.append(msg)

        self.assertTrue(api.apply_peer_values(msgs))

        for bus, p, q in (("B", -1.0, -0.5), ("C", -2.0, -0.3)):
            with self.subTest(bus=bus):
                self.assertAlmostEqual(network.generators.at[bus + "_gen", "p_set"], p)
                self.assertAlmostEqual(network.generators.at[bus + "_gen", "q_set"], q)


if __name__ == "__main__":
    unittest.main()