"""Cloud upload must never block the control loop (IF-15): flush sends outside the lock."""
import threading
import time
import unittest

from gateway.rover_v1.cloud_sync import BackgroundFlusher, CloudSync


class Clock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


class BlockingSender:
    def __init__(self):
        self.release, self.entered, self.sent = threading.Event(), threading.Event(), []

    def __call__(self, device, batch):
        self.entered.set()
        if not self.release.wait(5):
            raise OSError("test_timeout")
        self.sent.extend(e["event_id"] for e in batch)


def topic():
    return "rover/v1/mission/status"


class NonBlockingTest(unittest.TestCase):
    def test_enqueue_proceeds_while_a_send_is_in_flight(self):
        sender, clock = BlockingSender(), Clock()
        cloud = CloudSync(sender, clock, downsample_ms=0)
        cloud.enqueue("gateway01", "a", 1, {"state": "IDLE"}, topic=topic())
        t = threading.Thread(target=cloud.flush)
        t.start()
        self.assertTrue(sender.entered.wait(2))
        start = time.monotonic()
        self.assertTrue(cloud.enqueue("gateway01", "b", 2, {"state": "READY"}, topic=topic()))
        self.assertLess(time.monotonic() - start, 0.5)
        sender.release.set()
        t.join(2)
        self.assertEqual(sender.sent, ["a"])
        self.assertEqual([e["event_id"] for e in cloud.pending()], ["b"])

    def test_entry_dropped_by_bounds_during_send_does_not_corrupt_queue(self):
        sender, clock = BlockingSender(), Clock()
        cloud = CloudSync(sender, clock, downsample_ms=0, max_items=1)
        cloud.enqueue("gateway01", "a", 1, {"state": "IDLE"}, topic="rover/v1/node/distance")
        t = threading.Thread(target=cloud.flush)
        t.start()
        self.assertTrue(sender.entered.wait(2))
        cloud.enqueue("gateway01", "b", 2, {"state": "READY"}, topic=topic())  # evicts "a"
        sender.release.set()
        t.join(2)
        self.assertEqual([e["event_id"] for e in cloud.pending()], ["b"])
        expected = len('{"state":"READY"}'.encode()) + 64
        self.assertEqual(cloud.pending_bytes(), expected)
        self.assertEqual(cloud.dropped, 1)

    def test_permanently_rejected_batch_is_dropped_not_retried_forever(self):
        from gateway.rover_v1.cloud_sync import PermanentSendError
        calls = []

        def sender(device, batch):
            calls.append([e["event_id"] for e in batch])
            if batch[0]["event_id"] == "bad":
                raise PermanentSendError("telemetry_http_400")
        cloud = CloudSync(sender, Clock(), downsample_ms=0, max_batch=1)
        cloud.enqueue("gateway01", "bad", 1, {"state": "?"}, topic=topic())
        cloud.enqueue("gateway01", "good", 2, {"state": "IDLE"}, topic=topic())
        self.assertEqual(cloud.flush(), "rejected")
        self.assertEqual(cloud.flush(), "sent")
        self.assertEqual(calls, [["bad"], ["good"]])
        self.assertEqual((cloud.rejected, cloud.pending()), (1, []))


class BackgroundFlusherTest(unittest.TestCase):
    def test_flushes_periodically_and_stops(self):
        sent = []
        cloud = CloudSync(lambda d, b: sent.extend(e["event_id"] for e in b), Clock(),
                          downsample_ms=0)
        flusher = BackgroundFlusher(cloud, period_s=0.01)
        flusher.start()
        cloud.enqueue("gateway01", "x", 1, {"state": "IDLE"}, topic=topic())
        deadline = time.monotonic() + 2
        while not sent and time.monotonic() < deadline:
            time.sleep(0.01)
        flusher.stop()
        self.assertEqual(sent, ["x"])
        self.assertFalse(flusher.is_alive())

    def test_sender_exception_never_kills_the_thread(self):
        calls = []

        def sender(d, b):
            calls.append(1)
            raise ValueError("boom")
        clock = Clock()
        cloud = CloudSync(sender, clock, downsample_ms=0, retry_initial_ms=0)
        flusher = BackgroundFlusher(cloud, period_s=0.01)
        flusher.start()
        cloud.enqueue("gateway01", "x", 1, {"state": "IDLE"}, topic=topic())
        deadline = time.monotonic() + 2
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        alive = flusher.is_alive()
        flusher.stop()
        self.assertTrue(alive)
        self.assertGreaterEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
