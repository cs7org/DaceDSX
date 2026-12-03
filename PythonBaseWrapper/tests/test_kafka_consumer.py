import sys
import unittest
from unittest.mock import MagicMock, patch

import kafka_stub  # noqa: F401  must precede the wrapper imports
from KafkaConsumer import KafkaConsumer
from confluent_kafka import KafkaError
from confluent_kafka.avro.serializer import SerializerError


class SubscribeTest(unittest.TestCase):
    def test_restart_after_error_keeps_later_subscriptions(self):
        consumer = KafkaConsumer('broker', 'registry', ['a'], 'id')
        consumer.subscribe(['a', 'b'])
        consumer.consumer.poll = MagicMock(side_effect=RuntimeError('broken'))
        with patch.object(sys.modules['KafkaConsumer'], 'AvroConsumerStrKey') as newConsumer:
            consumer.poll(0.1)
        newConsumer.return_value.subscribe.assert_called_once_with(['a', 'b'])


class StrictPollingTest(unittest.TestCase):
    def test_strict_poll_ignores_expected_kafka_errors(self):
        for error_code in (KafkaError.UNKNOWN_TOPIC_OR_PART, KafkaError._PARTITION_EOF):
            with self.subTest(error_code=error_code):
                consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id', strict=True)
                msg = MagicMock()
                msg.error.return_value.code.return_value = error_code
                underlying = consumer.consumer
                underlying.poll = MagicMock(return_value=msg)
                self.assertIsNone(consumer.poll(0.1))
                self.assertIs(consumer.consumer, underlying)
                underlying.poll.assert_called_once_with(0.1)

    def test_strict_poll_raises_on_unexpected_kafka_error(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id', strict=True)
        msg = MagicMock()
        msg.error.return_value.code.return_value = KafkaError._ALL_BROKERS_DOWN
        consumer.consumer.poll = MagicMock(return_value=msg)
        with self.assertRaises(RuntimeError):
            consumer.poll(0.1)

    def test_strict_poll_returns_valid_message(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id', strict=True)
        msg = MagicMock()
        msg.error.return_value = None
        consumer.consumer.poll = MagicMock(return_value=msg)
        self.assertIs(consumer.poll(0.1), msg)
        consumer.consumer.poll.assert_called_once_with(0.1)

    def test_strict_poll_returns_none_when_no_message(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id', strict=True)
        consumer.consumer.poll = MagicMock(return_value=None)
        self.assertIsNone(consumer.poll(0.1))
        consumer.consumer.poll.assert_called_once_with(0.1)

    def test_strict_poll_raises_deserialization_error(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id', strict=True)
        consumer.consumer.poll = MagicMock(side_effect=SerializerError('unknown schema ID'))
        with self.assertRaises(SerializerError):
            consumer.poll(0.1)

if __name__ == '__main__':
    unittest.main()
