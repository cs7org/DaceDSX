import sys
import unittest
from unittest.mock import MagicMock, patch

import kafka_stub  # noqa: F401  must precede the wrapper imports
from KafkaConsumer import KafkaConsumer


class SubscribeTest(unittest.TestCase):
    def test_restart_after_error_keeps_later_subscriptions(self):
        consumer = KafkaConsumer('broker', 'registry', ['a'], 'id')
        consumer.subscribe(['a', 'b'])
        consumer.consumer.poll = MagicMock(side_effect=RuntimeError('broken'))
        with patch.object(sys.modules['KafkaConsumer'], 'AvroConsumerStrKey') as newConsumer:
            consumer.poll(0.1)
        newConsumer.return_value.subscribe.assert_called_once_with(['a', 'b'])


class MessageReceptionTest(unittest.TestCase):
    def message(self, offset, partition=0):
        msg = MagicMock()
        msg.error.return_value = None
        msg.topic.return_value = 'grid.power'
        msg.partition.return_value = partition
        msg.offset.return_value = offset
        return msg

    def test_poll_suppresses_duplicate_and_previous_offsets(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        first = self.message(5)
        previous_message = self.message(4)
        duplicate = self.message(5)
        next_message = self.message(6)
        consumer.consumer.poll = MagicMock(side_effect=[first, previous_message, duplicate, next_message])
        self.assertIs(consumer.poll(0.1), first)
        self.assertIsNone(consumer.poll(0.1))
        self.assertIsNone(consumer.poll(0.1))
        self.assertIs(consumer.poll(0.1), next_message)
        self.assertEqual(consumer.lastOffsets, {('grid.power', 0): 6})

    def test_poll_tracks_offsets_independently_per_partition(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        first = self.message(5, partition=0)
        second = self.message(5, partition=1)
        duplicate = self.message(5, partition=0)
        fourth = self.message(6, partition=1)
        consumer.consumer.poll = MagicMock(side_effect=[first, second, duplicate, fourth])
        self.assertIs(consumer.poll(0.1), first)
        self.assertIs(consumer.poll(0.1), second)
        self.assertIsNone(consumer.poll(0.1))
        self.assertIs(consumer.poll(0.1), fourth)
        self.assertEqual(consumer.lastOffsets, {('grid.power', 0): 5, ('grid.power', 1): 6})

    def test_restart_retains_offsets(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        first = self.message(5, partition=0)
        second = self.message(8, partition=1)
        consumer.consumer.poll = MagicMock(side_effect=[first, second])
        self.assertIs(consumer.poll(0.1), first)
        self.assertIs(consumer.poll(0.1), second)
        with patch.object(sys.modules['KafkaConsumer'], 'AvroConsumerStrKey') as newConsumer:
            consumer._restart()
        self.assertIs(consumer.consumer, newConsumer.return_value)
        self.assertEqual(consumer.lastOffsets, {('grid.power', 0): 5, ('grid.power', 1): 8})

if __name__ == '__main__':
    unittest.main()
