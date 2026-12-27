import unittest
from unittest import mock

from test_step_failure import import_wrapper
from test_minimal_network import make_api


class SyncTopicsTest(unittest.TestCase):

    def test_timesync_waits_for_announced_peer_bus_message(self):
        module = import_wrapper()
        peer = make_api()
        wrapper = module.PyPSAWrapper(peer.scenarioID, "pypsa1")
        time_sync = module.TimeSync("broker", "registry", wrapper.timeTopic, wrapper.kid, logging=False)
        for pattern in wrapper.regexTopic:
            time_sync.addExpectedPattern(pattern)
        topic = peer.get_topic("B")
        time_sync.processSyncMsg({"Sender": "peer", "Action": "join", "Time": 0, "Epoch": 0, "Messages": {}})
        time_sync.processSyncMsg({"Sender": "peer", "Action": "request", "Time": 1000, "Epoch": 0, "Messages": {topic: 1}})
        self.assertFalse(time_sync.msgCountOK())

    def test_peer_bus_messages_are_counted_by_full_topic(self):
        module = import_wrapper()
        peer = make_api()
        wrapper = module.PyPSAWrapper(peer.scenarioID, "pypsa1")
        wrapper.timeSync = mock.Mock()
        topic = peer.get_topic("B")
        msg = mock.Mock()
        msg.topic.return_value = topic
        msg.timestamp.return_value = (0, 1000)
        msg.value.return_value = {"name": "B", "control": "PQ", "p": "1.0", "q": "0.2", "v_mag_pu": "1.0", "v_ang": "0.0"}
        wrapper.processMsg(msg)
        wrapper.timeSync.notifiyAboutReceivedMessage.assert_called_once_with(topic)


if __name__ == "__main__":
    unittest.main()
