import unittest
from struct import pack
from unittest.mock import Mock, patch, call

import kafka_stub  # noqa: F401
from MessageBuffer import MessageBuffer, collectPeerMsgs


def message_at(topic, timestamp):
    message = Mock()
    message.topic.return_value = topic
    message.headers.return_value = [('time', pack('!q', timestamp))]
    return message


class MessageBufferTest(unittest.TestCase):
    def test_take_returns_messages_in_simulation_time_order(self):
        message_buffer = MessageBuffer()

        msg_3000 = message_at('A', 3000)
        msg_1000 = message_at('A', 1000)
        msg_2000 = message_at('A', 2000)
        msg_4000 = message_at('A', 4000)

        message_buffer.add(msg_3000)
        message_buffer.add(msg_2000)
        message_buffer.add(msg_4000)
        message_buffer.add(msg_1000)

        self.assertEqual(message_buffer.take(3000), [msg_1000, msg_2000])
        self.assertEqual(message_buffer.take(4000), [msg_3000])
        self.assertEqual(message_buffer.take(5000), [msg_4000])
        self.assertEqual(message_buffer.take(5000), [])

    def test_take_filters_topic_without_losing_other_messages(self):
        message_buffer = MessageBuffer()

        power_1000 = message_at('power', 1000)
        voltage_1000 = message_at('voltage', 1000)
        power_2000 = message_at('power', 2000)

        message_buffer.add(power_1000)
        message_buffer.add(voltage_1000)
        message_buffer.add(power_2000)

        self.assertEqual(message_buffer.take(3000, topic='power'), [power_1000, power_2000])
        self.assertEqual(message_buffer.take(3000, topic='voltage'), [voltage_1000])


class CollectPeerMsgsTest(unittest.TestCase):
    def test_collect_peer_msgs_filters_old_and_keeps_latest_per_topic(self):
        consumer = Mock()

        old_C = message_at('C', 2000)
        A_3000 = message_at('A', 3000)
        B_3000 = message_at('B', 3000)
        A_4000 = message_at('A', 4000)

        consumer.poll.side_effect = [old_C, A_3000, B_3000, A_4000, None]
        msgs = collectPeerMsgs(consumer, now=3000, timeout=5.0, quiet=0.1, expected=('A', 'B'))
        self.assertEqual(msgs, [A_4000, B_3000])

    def test_collect_peer_msgs_waits_for_missing_expected_topic(self):
        consumer = Mock()

        msg_A = message_at('A', 3000)
        msg_B = message_at('B', 3000)

        consumer.poll.side_effect = [msg_A, None, msg_B, None]
        msgs = collectPeerMsgs(consumer, now=3000, timeout=5.0, quiet=0.1, expected=('A', 'B'))

        self.assertEqual(msgs, [msg_A, msg_B])
        self.assertEqual(consumer.poll.call_count, 4)

    def test_collect_peer_msgs_returns_available_messages_on_timeout(self):
        consumer = Mock()

        msg_A = message_at('A', 3000)
        consumer.poll.return_value = msg_A

        with patch('MessageBuffer.time.monotonic', side_effect=[100, 100, 102, 105]):
            msgs = collectPeerMsgs(consumer, now=3000, timeout=5.0, expected=('A', 'B'))

        self.assertEqual(msgs, [msg_A])
        self.assertEqual(consumer.poll.call_args_list, [call(5), call(3)])

    def test_collect_peer_msgs_without_expected_topics_waits_for_first_message(self):
        consumer = Mock()

        msg_A = message_at('A', 3000)
        msg_B = message_at('B', 3000)

        consumer.poll.side_effect = [None, msg_A, msg_B, None]
        msgs = collectPeerMsgs(consumer, now=3000, timeout=5.0, quiet=0.1)

        self.assertEqual(msgs, [msg_A, msg_B])
        self.assertEqual(consumer.poll.call_count, 4)

    def test_collect_peer_msgs_returns_empty_on_timeout(self):
        consumer = Mock()
        consumer.poll.return_value = None

        with patch('MessageBuffer.time.monotonic', side_effect=[100, 100, 105]):
            msgs = collectPeerMsgs(consumer, now=3000, timeout=5.0)

        self.assertEqual(msgs, [])
        self.assertEqual(consumer.poll.call_count, 1)


if __name__ == '__main__':
    unittest.main()
