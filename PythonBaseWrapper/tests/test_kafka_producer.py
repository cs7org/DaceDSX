import unittest
from unittest.mock import MagicMock, call

import kafka_stub  # noqa: F401
from KafkaProducer import KafkaProducer
from TimeSync import TimeSync
from MessageBuffer import getMsgTime, getMsgSender


class ProducerDeliveryTest(unittest.TestCase):

    def test_failed_publication_does_not_increase_message_count(self):
        sync = TimeSync('broker', 'registry', 'sync', 'me', logging=False)
        producer = KafkaProducer('broker', 'registry', 'me', useAvro=False, deliveryTimeout=1.0)
        producer.on_sent = sync.notifiyAboutSentMessage
        underlying = producer.producer

        underlying.produce = MagicMock(side_effect=lambda **kw: kw['on_delivery'](None, MagicMock()))
        underlying.flush = MagicMock(return_value=0)
        producer.produce('grid.power', {'value': 100})
        underlying.produce.side_effect = (lambda **kw: kw['on_delivery'](RuntimeError('failed'), None))
        with self.assertRaisesRegex(RuntimeError, 'Kafka delivery failed'):
            producer.produce('grid.power', {'value': 200})
        self.assertEqual(sync.getSentMsgDiff(), {'grid.power': 1})
        self.assertEqual(underlying.flush.call_args_list, [call(1.0), call(1.0)])

    def test_pending_delivery_does_not_notify_timesync(self):
        producer = KafkaProducer('broker', 'registry', 'me', useAvro=False, deliveryTimeout=1.0)
        producer.on_sent = MagicMock()

        underlying = producer.producer
        underlying.produce = MagicMock()
        underlying.flush = MagicMock(return_value=1)

        with self.assertRaisesRegex(RuntimeError, 'Kafka delivery failed'):
            producer.produce('grid.power', {'value': 100})

        underlying.produce.assert_called_once()
        underlying.flush.assert_called_once_with(1.0)
        producer.on_sent.assert_not_called()

    def test_produced_message_headers_can_be_read(self):
        producer = KafkaProducer('broker', 'registry', 'A', useAvro=False)
        underlying = producer.producer
        underlying.produce = MagicMock()
        producer.produce('grid.power', {'value': 100}, key='bus1', timestamp=150)
        sent = underlying.produce.call_args.kwargs
        self.assertEqual(sent['topic'], 'grid.power')
        self.assertEqual(sent['value'], {'value': 100})
        self.assertEqual(sent['key'], 'bus1')
        received = MagicMock()
        received.headers.return_value = list(sent['headers'].items())
        self.assertEqual(getMsgTime(received), 150)
        self.assertEqual(getMsgSender(received), 'A')


if __name__ == '__main__':
    unittest.main()