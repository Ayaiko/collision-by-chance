"""Bounded, observation-only cloud sync (IF-15).

enqueue() is O(1)-ish and never performs I/O, so it cannot block the serial,
AI or mission loops. flush() sends per-device batches through an injected
sender (e.g. ThingsBoard HTTPS device API) with capped exponential backoff.
Routine telemetry is downsampled per (device, topic); events are kept.
When over the count/byte bound, the oldest routine telemetry is dropped first.
There is deliberately no way to receive commands from the cloud.

Thread safety: enqueue/flush/pending may run on different threads. The sender
is called *outside* the lock, so a slow network never blocks enqueue on the
control loop; `BackgroundFlusher` runs flush() on its own thread.
"""
import json
import threading
from collections import deque

TELEMETRY_PREFIXES = ("rover/v1/node/", "rover/v1/gateway/environment")


class PermanentSendError(OSError):
    """The server rejected this batch itself (e.g. HTTP 400/413): drop it, don't retry."""


class CloudSync:
    def __init__(self, sender, clock_ms, *, max_items=10_000, max_bytes=5_000_000,
                 downsample_ms=5000, retry_initial_ms=1000, retry_max_ms=60_000, max_batch=100):
        self.sender, self.clock_ms = sender, clock_ms
        self.max_items, self.max_bytes = max_items, max_bytes
        self.downsample_ms, self.max_batch = downsample_ms, max_batch
        self.retry_initial_ms, self.retry_max_ms = retry_initial_ms, retry_max_ms
        self._queue = deque()
        self._bytes = 0
        self._ids = set()
        self._recent_sent = deque(maxlen=1000)
        self._last_kept = {}
        self.dropped = 0
        self.rejected = 0
        self.failures = 0
        self.next_attempt_ms = 0
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()  # one flush at a time

    # ---------------------------------------------------------------- intake
    def enqueue(self, device_id, event_id, utc_ms, values, *, topic):
        with self._lock:
            return self._enqueue(device_id, event_id, utc_ms, values, topic)

    def _enqueue(self, device_id, event_id, utc_ms, values, topic):
        if event_id in self._ids or event_id in self._recent_sent:
            return False
        routine = topic.startswith(TELEMETRY_PREFIXES)
        now = self.clock_ms()
        if routine and self.downsample_ms:
            last = self._last_kept.get((device_id, topic))
            if last is not None and now - last < self.downsample_ms:
                return False
            self._last_kept[(device_id, topic)] = now
        entry = {"event_id": event_id, "device_id": device_id, "topic": topic, "utc_ms": utc_ms,
                 "values": values, "routine": routine}
        entry["size"] = len(json.dumps(values, separators=(",", ":")).encode()) + 64
        self._queue.append(entry)
        self._ids.add(event_id)
        self._bytes += entry["size"]
        self._enforce_bounds()
        return True

    def _enforce_bounds(self):
        while self._queue and (len(self._queue) > self.max_items or self._bytes > self.max_bytes):
            victim = next((e for e in self._queue if e["routine"]), self._queue[0])
            self._queue.remove(victim)
            self._forget(victim)
            self.dropped += 1

    def _forget(self, entry):
        self._ids.discard(entry["event_id"])
        self._bytes -= entry["size"]

    # ------------------------------------------------------------- inspection
    def pending(self):
        with self._lock:
            return [{k: e[k] for k in ("event_id", "device_id", "topic", "utc_ms", "values")}
                    for e in self._queue]

    def pending_bytes(self):
        with self._lock:
            return self._bytes

    # ----------------------------------------------------------------- output
    def flush(self):
        with self._flush_lock:
            return self._flush()

    def _flush(self):
        now = self.clock_ms()
        with self._lock:
            if now < self.next_attempt_ms:
                return "backoff"
            if not self._queue:
                return "empty"
            batches = {}
            for e in list(self._queue)[: self.max_batch]:
                batches.setdefault(e["device_id"], []).append(e)
        for device_id, entries in batches.items():
            batch = [{"event_id": e["event_id"], "utc_ms": e["utc_ms"], "values": e["values"]}
                     for e in entries]
            try:
                self.sender(device_id, batch)  # network I/O outside the lock
            except PermanentSendError:
                with self._lock:
                    self._remove_sent(entries)
                    self.rejected += len(entries)
                return "rejected"
            except Exception:  # network/HTTP errors must never escape into control loops
                with self._lock:
                    self.failures += 1
                    delay = min(self.retry_initial_ms * 2 ** (self.failures - 1), self.retry_max_ms)
                    self.next_attempt_ms = now + delay
                return "failed"
            with self._lock:
                self._remove_sent(entries)
        with self._lock:
            self.failures, self.next_attempt_ms = 0, 0
        return "sent"


    def _remove_sent(self, entries):
        """Remove a finished batch in one O(n) pass (entries may have been evicted meanwhile)."""
        done = {e["event_id"] for e in entries if e["event_id"] in self._ids}
        if done:
            kept = deque()
            for e in self._queue:
                if e["event_id"] in done:
                    self._forget(e)
                else:
                    kept.append(e)
            self._queue = kept
        self._recent_sent.extend(e["event_id"] for e in entries)


class BackgroundFlusher(threading.Thread):
    """Calls cloud.flush() every period_s on a daemon thread until stop()."""

    def __init__(self, cloud, period_s=1.0):
        super().__init__(name="rover-cloud-flush", daemon=True)
        self.cloud, self.period_s = cloud, period_s
        self._stop_event = threading.Event()
        self.errors = 0

    def run(self):
        while not self._stop_event.wait(self.period_s):
            try:
                self.cloud.flush()
            except Exception:  # flush already contains sender errors; belt and braces
                self.errors += 1

    def stop(self, timeout_s=5.0):
        self._stop_event.set()
        if self.is_alive():
            self.join(timeout_s)

def thingsboard_payload(batch):
    """Body for POST /api/v1/<device-token>/telemetry, keeping original timestamps."""
    return [{"ts": e["utc_ms"], "values": e["values"]} for e in batch]
