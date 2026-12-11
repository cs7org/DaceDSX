import sys
import threading
import unittest
from unittest.mock import MagicMock, call, patch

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
            self.assertIsNone(consumer.poll(0.1))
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
        
        
class BackgroundListeningTest(unittest.TestCase):
    def test_callback_exception_does_not_stop_processing(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        consumer.consumer.close = MagicMock()
        first = MagicMock()
        second = MagicMock()
        consumer.poll = MagicMock(side_effect=[first, None, second])
        received = []

        def callback(msg):
            received.append(msg)
            if msg is first:
                raise RuntimeError('callback failed')
            consumer.running = False

        consumer.cb = callback
        with patch('KafkaConsumer.traceback.print_exc') as print_exc:
            consumer.run()
        self.assertEqual(received, [first, second])
        self.assertEqual(consumer.poll.call_args_list, [call(1), call(1), call(1)])
        print_exc.assert_called_once_with()
        consumer.consumer.close.assert_called_once_with()

    def test_stop_without_background_thread_closes_consumer(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        self.assertIsNone(consumer.th)
        consumer.consumer.close = MagicMock()
        consumer.stop()
        self.assertFalse(consumer.running)
        consumer.consumer.close.assert_called_once_with()

    def test_listen_in_background_and_stop_from_external_thread(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        in_poll = threading.Event()
        release_poll = threading.Event()
        close_threads = []
        joined = False

        def fake_poll(timeout):
            in_poll.set()
            release_poll.wait(timeout=2.0)
            return None

        consumer.poll = fake_poll
        consumer.consumer.close = MagicMock(
            side_effect=lambda: close_threads.append(threading.current_thread())
        )

        consumer.listenInBG()
        self.assertIsInstance(consumer.th, threading.Thread)
        real_join = consumer.th.join
        try:
            self.assertTrue(in_poll.wait(timeout=2.0))

            def join_and_release():
                nonlocal joined
                joined = True
                self.assertFalse(consumer.running)
                release_poll.set()
                real_join(timeout=2.0)

            consumer.th.join = join_and_release
            consumer.stop()
            self.assertTrue(joined)
            self.assertFalse(consumer.running)
            self.assertFalse(consumer.th.is_alive())
            self.assertEqual(close_threads, [consumer.th])
        finally:
            release_poll.set()
            if consumer.th.is_alive():
                consumer.running = False
                real_join(timeout=2.0)

    def test_stop_from_listener_thread_skips_join(self):
        consumer = KafkaConsumer('broker', 'registry', ['grid.power'], 'id')
        msg = MagicMock()
        consumer.poll = MagicMock(side_effect=[msg])
        callback_errors = []
        closed_during_callback = []
        close_threads = []

        def callback(received):
            try:
                consumer.stop()
            except Exception as exc:
                callback_errors.append(exc)
            closed_during_callback.append(consumer.consumer.close.called)

        consumer.cb = callback
        consumer.consumer.close = MagicMock(
            side_effect=lambda: close_threads.append(threading.current_thread())
        )

        consumer.listenInBG()
        consumer.th.join(timeout=2.0)

        self.assertFalse(consumer.th.is_alive())
        self.assertFalse(consumer.running)
        self.assertEqual(callback_errors, [])
        self.assertEqual(closed_during_callback, [False])
        self.assertEqual(close_threads, [consumer.th])


if __name__ == '__main__':
    unittest.main()
