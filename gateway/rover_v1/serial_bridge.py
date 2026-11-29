"""Pi-side USB serial bridge for the v1 NDJSON contract.

Owns exactly one SerialTransport. Frames and validates node output, tracks node
identity (boot_id/seq), link health on the Pi's own monotonic clock, and gates
outgoing commands. It never queues motion: every accepted command is written
immediately or raises. The ESP32 remains the authority for motor safety; this
gate only prevents the Pi from sending commands that the protocol forbids.
"""
from glob import glob

from .serial_contract import ContractError, LineDecoder, encode

NODE_TYPES = ("hello", "telemetry", "status")
COMMAND_TYPES = ("arm", "drive", "stop")
READ_CHUNK = 512
MAX_READS_PER_POLL = 16  # bounds work per poll (~8 KiB at 115200 baud ≈ 0.7 s of data)


class BridgeError(RuntimeError):
    pass


class FakeTransport:
    """In-memory SerialTransport for tests and simulators. Labelled mock."""
    simulated = True

    def __init__(self):
        self._rx = bytearray()
        self.written = []
        self.fail_next_read = None
        self.fail_next_write = None
        self.closed = False

    def incoming(self, data):
        self._rx += data

    def read(self, max_bytes, timeout_s):
        if self.fail_next_read is not None:
            exc, self.fail_next_read = self.fail_next_read, None
            raise exc
        data = bytes(self._rx[:max_bytes])
        del self._rx[:max_bytes]
        return data

    def write(self, frame):
        if self.fail_next_write is not None:
            exc, self.fail_next_write = self.fail_next_write, None
            raise exc
        self.written.append(bytes(frame))

    def close(self):
        self.closed = True


class PySerialTransport:
    """Real USB serial adapter. Imports pyserial lazily so the core stays hardware-free."""
    simulated = False

    def __init__(self, port, baudrate=115200, *, read_only=False):
        import serial  # pyserial; only required on the Pi

        self.read_only = read_only
        options = dict(baudrate=baudrate, bytesize=8, parity="N", stopbits=1,
                       timeout=0, write_timeout=0.05)
        if read_only:
            self._serial = serial.Serial(port=None, exclusive=True, **options)
            self._serial.dtr = self._serial.rts = False
            self._serial.port = port
            try:
                self._serial.open()
                self._serial.reset_input_buffer()
            except OSError:
                self._serial.close()
                raise
        else:
            self._serial = serial.Serial(port, **options)

    def read(self, max_bytes, timeout_s):
        self._serial.timeout = timeout_s
        return self._serial.read(max_bytes)

    def write(self, frame):
        if self.read_only:
            raise BridgeError("read_only_serial_transport")
        written = self._serial.write(frame)
        if written != len(frame):
            raise OSError("partial_write")

    def close(self):
        self._serial.close()


def discover_port(globber=glob):
    """Prefer stable /dev/serial/by-id names; never guess between several devices."""
    by_id = sorted(globber("/dev/serial/by-id/*"))
    if len(by_id) == 1:
        return by_id[0]
    if len(by_id) > 1:
        raise BridgeError("ambiguous_serial_port")
    candidates = sorted(globber("/dev/ttyACM*")) + sorted(globber("/dev/ttyUSB*"))
    if len(candidates) == 1:
        return candidates[0]
    raise BridgeError("ambiguous_serial_port" if candidates else "no_serial_port")


class SerialBridge:
    def __init__(self, transport, clock_ms, *, link_timeout_ms=500):
        self.transport = transport
        self.clock_ms = clock_ms
        self.link_timeout_ms = link_timeout_ms
        self.decoder = LineDecoder()
        self.connected = False
        self.boot_id = None
        self.last_node_seq = 0
        self.last_frame_ms = None
        self.latest_telemetry = None
        self.latest_received_ms = None
        self._reset_session()

    # ------------------------------------------------------------------ state
    def _reset_session(self):
        self.session_id = None
        self.session_armed = False
        self.pending_arm = None   # (command_id, session_id, seq)
        self.last_command_seq = 0

    def _link_down(self, events):
        if self.connected:
            events.append(("link", False))
        self.connected = False
        self._reset_session()

    # ------------------------------------------------------------------- input
    def poll(self, timeout_s=0.0):
        events = []
        # Drain what is available (bounded) so telemetry cannot back up behind
        # a fixed-size read; only the first read may block for timeout_s.
        for attempt in range(MAX_READS_PER_POLL):
            try:
                data = self.transport.read(READ_CHUNK, timeout_s if attempt == 0 else 0.0)
            except OSError:
                self.decoder = LineDecoder()
                events.append(("error", "transport_read_failed"))
                self._link_down(events)
                return events
            if not data:
                break
            frames, errors = self.decoder.feed(data)
            events += [("error", e) for e in errors]
            for frame in frames:
                self._handle(frame, events)
        now = self.clock_ms()
        if self.connected and now - self.last_frame_ms >= self.link_timeout_ms:
            self._link_down(events)
        return events

    def _handle(self, frame, events):
        if frame["type"] not in NODE_TYPES:
            events.append(("error", "unexpected_frame_type"))
            return
        now = self.clock_ms()
        if frame["boot_id"] != self.boot_id:
            if self.boot_id is not None:
                events.append(("reboot", self.boot_id, frame["boot_id"]))
            self.boot_id = frame["boot_id"]
            self.last_node_seq = 0
            self.latest_telemetry = None
            self.latest_received_ms = None
            self._reset_session()
        if frame["seq"] <= self.last_node_seq:
            events.append(("error", "stale_seq"))
            return
        self.last_node_seq = frame["seq"]
        self.last_frame_ms = now
        if not self.connected:
            self.connected = True
            events.append(("link", True))
        if frame["type"] == "telemetry":
            self.latest_telemetry = frame
            self.latest_received_ms = now
        elif frame["type"] == "status":
            self._on_status(frame)
        events.append(("frame", frame))

    def _on_status(self, status):
        if self.pending_arm and status["command_id"] == self.pending_arm[0]:
            command_id, session_id, seq = self.pending_arm
            self.pending_arm = None
            if status["accepted"] and status["session_id"] == session_id:
                self.session_id, self.session_armed = session_id, True
                self.last_command_seq = seq
            return
        if self.session_armed and (status["session_id"] != self.session_id):
            # Node reports no/different session: lease expired, fault or stop.
            self._reset_session()

    # ------------------------------------------------------------------ output
    def send(self, command):
        try:
            frame = encode(command)  # schema + semantic validation first
        except ContractError as exc:
            raise BridgeError("invalid_command") from exc
        kind = command["type"]
        if kind not in COMMAND_TYPES:
            raise BridgeError("not_a_command")
        if kind == "stop":
            self._reset_session()  # revoke locally before the write can fail
            self._write(frame)
            return
        if not self.connected or self.boot_id is None:
            raise BridgeError("link_not_ready")
        if command["boot_id"] != self.boot_id:
            raise BridgeError("wrong_boot")
        if kind == "arm":
            if self.session_armed or self.pending_arm:
                raise BridgeError("session_already_active")
            self.pending_arm = (command["command_id"], command["session_id"], command["seq"])
            self._write(frame)
            return
        if not self.session_armed:
            raise BridgeError("session_not_armed")
        if command["session_id"] != self.session_id:
            raise BridgeError("wrong_session")
        if command["seq"] <= self.last_command_seq:
            raise BridgeError("non_increasing_seq")
        self._write(frame)
        self.last_command_seq = command["seq"]

    def _write(self, frame):
        try:
            self.transport.write(frame)
        except OSError as exc:
            self._reset_session()
            raise BridgeError("transport_write_failed") from exc
