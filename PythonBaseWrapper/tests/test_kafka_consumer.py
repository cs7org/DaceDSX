import sys
import unittest
from unittest.mock import MagicMock, patch

import kafka_stub  # noqa: F401  must precede the wrapper imports
from KafkaConsumer import KafkaConsumer
from confluent_kafka.avro.serializer import SerializerError


class SubscribeTest(unittest.TestCase):
    def test_restart_after_error_keeps_later_subscriptions(self):
        consumer = KafkaConsumer('broker', 'registry', ['a'], 'id')
        consumer.subscribe(['a', 'b'])
        consumer.consumer.poll = MagicMock(side_effect=RuntimeError('broken'))
        with patch.object(sys.modules['KafkaConsumer'], 'AvroConsumerStrKey') as newConsumer:
            self.assertIsNone(consumer.poll(0.1))
        newConsumer.return_value.subscribe.assert_called_once_with(['a', 'b'])


class ErrorHandlingTest(unittest.TestCase):
    def test_nonfatal_error_does_not_restart_consumer(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        msg = MagicMock()
        msg.error.return_value.fatal.return_value = False
        consumer.consumer.poll = MagicMock(return_value=msg)
        with patch.object(consumer, '_restart') as restart:
            result = consumer.poll(0.1)
        self.assertIsNone(result)
        restart.assert_not_called()

    def test_fatal_error_restarts_consumer(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        msg = MagicMock()
        msg.error.return_value.fatal.return_value = True
        msg.offset.return_value = 0
        consumer.consumer.poll = MagicMock(return_value=msg)
        with patch.object(consumer, '_restart') as restart:
            result = consumer.poll(0.1)
        self.assertIsNone(result)
        msg.error.return_value.fatal.assert_called_once_with()
        restart.assert_called_once_with()

    def test_deserialization_error_does_not_restart_consumer(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        consumer.consumer.poll = MagicMock(side_effect=SerializerError('unknown schema ID'))
        with patch.object(consumer, '_restart') as restart:
            result = consumer.poll(0.1)
        self.assertIsNone(result)
        restart.assert_not_called()

if __name__ == '__main__':
    unittest.main()
