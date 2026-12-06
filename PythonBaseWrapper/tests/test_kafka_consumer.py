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


class BackgroundListeningTest(unittest.TestCase):
    def test_callback_exception_does_not_stop_processing(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        consumer.consumer.close = MagicMock()
        first = MagicMock()
        second = MagicMock()
        consumer.poll = MagicMock(side_effect=[first, second])
        received = []

        def callback(msg):
            received.append(msg)
            if msg is first:
                raise RuntimeError('callback failed')
            consumer.running = False

        consumer.cb = callback
        with patch('KafkaConsumer.traceback.print_exc'):
            consumer.run()
        self.assertEqual(received, [first, second])
        consumer.consumer.close.assert_called_once_with()

    def test_stop_without_background_thread_closes_consumer(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        self.assertIsNone(consumer.th)
        consumer.consumer.close = MagicMock()
        consumer.stop()
        self.assertFalse(consumer.running)
        consumer.consumer.close.assert_called_once_with()

    def test_stop_from_external_thread_joins_listener(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        consumer.consumer.close = MagicMock()
        listener = MagicMock()
        listener.is_alive.return_value = True
        consumer.th = listener
        consumer.stop()
        self.assertFalse(consumer.running)
        listener.join.assert_called_once_with()
        consumer.consumer.close.assert_not_called()

    def test_stop_from_listener_thread_skips_join(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        consumer.consumer.close = MagicMock()
        listener = MagicMock()
        listener.is_alive.return_value = True
        consumer.th = listener
        with patch('KafkaConsumer.threading.current_thread', return_value=listener):
            consumer.stop()
        self.assertFalse(consumer.running)
        listener.join.assert_not_called()
        consumer.consumer.close.assert_not_called()

    def test_listen_in_background_starts_listener_thread(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        with patch('KafkaConsumer.threading.Thread') as thread_class:
            consumer.listenInBG()
        thread_class.assert_called_once_with(target=consumer.run)
        self.assertIs(consumer.th, thread_class.return_value)
        thread_class.return_value.start.assert_called_once_with()

if __name__ == '__main__':
    unittest.main()
