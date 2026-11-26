"""Serve a single loopback-only software rover experiment."""

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from model import Rejected, Rover
from bottle_scene import BottleRover, IMAGE_HEIGHT, IMAGE_WIDTH, as_png, render

STATIC = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/controls.js": ("controls.js", "text/javascript; charset=utf-8"),
}


class SimServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, model=Rover):
        self.rover = model(time.monotonic())
        self.lock = threading.Lock()
        self.closed = threading.Event()
        super().__init__(("127.0.0.1", port), Handler)
        threading.Thread(target=self.tick, daemon=True).start()

    def tick(self):
        while not self.closed.wait(0.02):
            with self.lock:
                self.rover.advance(time.monotonic())

    def server_close(self):
        self.closed.set()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(2)

    def log_request(self, code="-", size="-"):
        if code not in (200, 409):
            super().log_request(code, size)

    def send_bytes(self, status, content_type, data):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_json(self, status, data):
        self.send_bytes(status, "application/json", json.dumps(data).encode())

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            self.send_bytes(200, content_type, (STATIC / name).read_bytes())
        elif self.path == "/api/state":
            with self.server.lock:
                data = json.dumps(self.server.rover.snapshot(time.monotonic())).encode()
            self.send_bytes(200, "application/json", data)
        elif (path in ("/api/camera.ppm", "/api/camera.png")
              and isinstance(self.server.rover, BottleRover)):
            with self.server.lock:
                pose = self.server.rover.frame_source()
            rgb = render(*pose)
            if path.endswith(".png"):
                self.send_bytes(200, "image/png", as_png(rgb))
            else:
                header = f"P6\n{IMAGE_WIDTH} {IMAGE_HEIGHT}\n255\n".encode()
                self.send_bytes(200, "image/x-portable-pixmap", header + rgb)
        else:
            self.send_json(404, {"error": "not_found"})

    def do_POST(self):
        if self.path != "/api/control":
            self.send_json(404, {"error": "not_found"})
            return
        length = self.headers.get("Content-Length", "")
        if (self.headers.get_content_type() != "application/json"
                or not length.isdecimal() or not 0 < int(length) <= 2048):
            self.send_json(400, {"error": "expected_json"})
            return
        origin = self.headers.get("Origin")
        if origin and origin != f'http://{self.headers.get("Host")}':
            self.send_json(403, {"error": "invalid_origin"})
            return
        try:
            request = json.loads(self.rfile.read(int(length)))
        except (TimeoutError, ValueError):
            self.send_json(400, {"error": "invalid_json"})
            return
        if not isinstance(request, dict):
            self.send_json(400, {"error": "invalid_json"})
            return
        try:
            data = self.control(request)
        except Rejected as error:
            self.send_json(409, {"error": str(error)})
        else:
            self.send_json(200, data)

    def control(self, request):
        with self.server.lock:
            now = time.monotonic()
            rover = self.server.rover
            rover.advance(now)
            action = request.get("action")
            if action == "arm":
                return {"lease": rover.arm(request.get("mode"), now)}
            if action == "pulse":
                rover.pulse(request.get("lease"), request.get("seq"), request.get("direction"), now)
            elif action == "release":
                if rover.lease is None or request.get("lease") != rover.lease:
                    raise Rejected("lease_expired")
                rover.stop("operator_stop", now)
            elif action == "stop":
                rover.stop("operator_stop", now)
            elif action == "reset":
                rover.reset(now)
            elif action == "scenario":
                rover.set_scenario(request.get("key"), request.get("enabled"), now)
            else:
                raise Rejected("unknown_action")
            return {"ok": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--bottles", action="store_true", help="open the camera and bottle scene")
    args = parser.parse_args()
    with SimServer(args.port, BottleRover if args.bottles else Rover) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
