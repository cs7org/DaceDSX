import unittest
from struct import pack
from unittest.mock import Mock

import kafka_stub  # noqa: F401
from MessageBuffer import MessageBuffer


class MessageBufferTest(unittest.TestCase):
    def test_take_returns_messages_in_simulation_time_order(self):
        message_buffer = MessageBuffer()

        def message_at(timestamp):
            message = Mock()
            message.headers.return_value = [('time', pack('!q', timestamp))]
            return message

        msg_3000 = message_at(3000)
        msg_1000 = message_at(1000)
        msg_2000 = message_at(2000)
        msg_4000 = message_at(4000)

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

        def message_at(topic, timestamp):
            message = Mock()
            message.topic.return_value = topic
            message.headers.return_value = [('time', pack('!q', timestamp))]
            return message

        power_1000 = message_at('power', 1000)
        voltage_1000 = message_at('voltage', 1000)
        power_2000 = message_at('power', 2000)

        message_buffer.add(power_1000)
        message_buffer.add(voltage_1000)
        message_buffer.add(power_2000)

        self.assertEqual(message_buffer.take(3000, topic='power'), [power_1000, power_2000])
        self.assertEqual(message_buffer.take(3000, topic='voltage'), [voltage_1000])


if __name__ == '__main__':
    unittest.main()
