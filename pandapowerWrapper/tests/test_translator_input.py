import unittest
from struct import pack
from unittest import mock

from test_step_failure import import_wrapper
from test_responsibility import init_api


class TranslatorInputTest(unittest.TestCase):
    def test_translator_input_is_available_before_timesync_notification(self):
        module = import_wrapper()
        wrapper = module.pandapowerWrapper("sce", "pp0")
        api = init_api("pp0")

        wrapper.api = api
        wrapper.timeSync = api.timeSync = mock.Mock(currentLocalTime=1000)

        topic = "provision.simulation.sce.energy.Bus.translator.B"

        msg = mock.Mock()
        msg.topic.return_value = topic
        msg.timestamp.return_value = (0, 1000)
        msg.headers.return_value = [("time", pack("!q", 1000))]
        msg.value.return_value = {
            "name": "B", "v_mag_pu": "1.0", "v_ang": "0.0",
            "p": "2.0", "q": "0.5"}

        def advance(_topic):
            api.timeSync.currentLocalTime = 2000
            api.prepareStep(1)
            self.assertAlmostEqual(api.network.sgen.p_mw.iloc[0], 2.0)
            self.assertAlmostEqual(api.network.sgen.q_mvar.iloc[0], 0.5)

        wrapper.timeSync.notifiyAboutReceivedMessage.side_effect = advance

        wrapper.processMsg(msg)

        wrapper.timeSync.notifiyAboutReceivedMessage.assert_called_once_with(topic)

    def test_translator_inputs_are_applied_at_the_correct_timestep(self):
        api = init_api("pp0")
        api.timeSync = mock.Mock()

        for timestamp, p, q in (
            (1500, 2.5, 0.6),
            (1000, 2.0, 0.5),
            (2000, 3.0, 0.8)):
            msg = mock.Mock()
            msg.headers.return_value = [("time", pack("!q", timestamp))]
            msg.value.return_value = {
                "name": "B", "v_mag_pu": "1.0", "v_ang": "0.0",
                "p": str(p), "q": str(q)}
            api.on_translator_msg(msg)

        for step, timestamp, p, q in (
            (0, 1000, 0.0, 0.0),
            (1, 2000, 2.5, 0.6),
            (2, 3000, 3.0, 0.8)):
            with self.subTest(timestamp=timestamp):
                api.timeSync.currentLocalTime = timestamp
                api.prepareStep(step)
                self.assertAlmostEqual(api.network.sgen.p_mw.iloc[0], p)
                self.assertAlmostEqual(api.network.sgen.q_mvar.iloc[0], q)


if __name__ == "__main__":
    unittest.main()