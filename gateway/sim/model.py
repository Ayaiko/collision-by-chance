"""Deterministic rover and sensor model. Times are monotonic seconds."""

import math
import secrets

WIDTH, HEIGHT = 5.2, 3.2
ROVER_RADIUS = 0.17
CRATE = (3.35, 1.6, 0.38)
LEASE_S = 0.30
STALE_S = 0.30
STOP_M = 0.35
SENSOR_PERIOD_S = 0.05
DIRECTIONS = ("forward", "left", "right", "reverse")
SCENARIOS = ("crate", "tof_drop", "ir_trigger")


class Rejected(ValueError):
    pass


class Rover:
    def __init__(self, now):
        self.scenario = dict(crate=True, tof_drop=False, ir_trigger=False)
        self.reset(now)

    def reset(self, now):
        self.x, self.y, self.heading = 0.85, HEIGHT / 2, 0.0
        self.previous = now
        self.sampled_at = None
        self.last_range = None
        self.path = [(self.x, self.y)]
        self.collisions = 0
        self.first_motion_at = None
        self.stop("ready", now)
        self.sample(now, force=True)

    def stop(self, reason, now):
        self.mode, self.motion, self.direction = "STOP", "idle", None
        self.lease, self.deadline, self.seq = None, None, 0
        self.reason, self.stopped_at = reason, now

    def arm(self, mode, now):
        if mode not in ("MANUAL", "AUTO"):
            raise Rejected("invalid_mode")
        if self.mode != "STOP":
            raise Rejected("stop_before_arming")
        if not self.tof_fresh(now):
            raise Rejected("sensor_stale")
        self.mode, self.reason = mode, "armed"
        self.first_motion_at = None
        self.lease = secrets.token_urlsafe(18)
        self.deadline = now + LEASE_S
        return self.lease

    def pulse(self, lease, sequence, direction, now):
        if self.lease is None or lease != self.lease or now >= self.deadline:
            raise Rejected("lease_expired")
        if type(sequence) is not int or not self.seq < sequence <= 2**31:
            raise Rejected("old_input")
        if direction is not None and (self.mode != "MANUAL" or direction not in DIRECTIONS):
            raise Rejected("invalid_direction")
        self.seq, self.direction, self.deadline = sequence, direction, now + LEASE_S

    def set_scenario(self, key, enabled, now):
        if key not in SCENARIOS or type(enabled) is not bool:
            raise Rejected("invalid_scenario")
        if key == "crate" and enabled and self.intersects_crate(self.x, self.y):
            raise Rejected("crate_overlaps_rover")
        self.scenario[key] = enabled
        self.sample(now, force=True)

    @staticmethod
    def intersects_crate(x, y):
        return math.hypot(x - CRATE[0], y - CRATE[1]) < CRATE[2] + ROVER_RADIUS

    def solid_circles(self):
        return (CRATE,) if self.scenario["crate"] else ()

    def ray(self):
        dx, dy = math.cos(self.heading), math.sin(self.heading)
        hits = [2.5]
        if abs(dx) > 1e-8:
            hits.append(((WIDTH if dx > 0 else 0) - self.x) / dx)
        if abs(dy) > 1e-8:
            hits.append(((HEIGHT if dy > 0 else 0) - self.y) / dy)
        for x, y, radius in self.solid_circles():
            vx, vy = x - self.x, y - self.y
            projection = vx * dx + vy * dy
            lateral = abs(vx * dy - vy * dx)
            if projection > 0 and lateral <= radius:
                hits.append(projection - math.sqrt(radius ** 2 - lateral ** 2))
        return max(0, min(hits) - ROVER_RADIUS)

    def sample(self, now, force=False):
        distance = self.ray()
        self.ir = self.scenario["ir_trigger"] or distance <= 0.24
        if not self.scenario["tof_drop"] and (
            force or self.sampled_at is None or now - self.sampled_at >= SENSOR_PERIOD_S
        ):
            self.last_range, self.sampled_at = distance, now

    def tof_fresh(self, now):
        return self.sampled_at is not None and now - self.sampled_at < STALE_S

    def advance(self, now):
        dt = min(max(now - self.previous, 0), 0.05)
        self.previous = now
        self.sample(now)
        if self.mode == "STOP":
            return
        if now >= self.deadline:
            self.stop("link_timeout", now)
            return
        if not self.tof_fresh(now):
            self.stop("sensor_stale", now)
            return
        # Require a controller heartbeat before the first motion in either mode.
        direction = ("forward" if self.mode == "AUTO" else self.direction) if self.seq else None
        self.motion = direction or "idle"
        if direction is None:
            self.reason = "released" if self.seq else "armed"
            return
        if self.ir or (direction == "forward" and self.last_range <= STOP_M):
            self.stop("obstacle", now)
            return
        self.reason = "moving"
        if not dt:
            return
        if direction in ("left", "right"):
            turn = -1 if direction == "left" else 1
            self.heading = (self.heading + turn * 1.65 * dt) % math.tau
            if self.first_motion_at is None:
                self.first_motion_at = now
            return
        speed = -0.23 if direction == "reverse" else (0.36 if self.mode == "AUTO" else 0.64)
        x = self.x + math.cos(self.heading) * speed * dt
        y = self.y + math.sin(self.heading) * speed * dt
        if not (ROVER_RADIUS <= x <= WIDTH - ROVER_RADIUS and
                ROVER_RADIUS <= y <= HEIGHT - ROVER_RADIUS) or (
                    any(math.hypot(x - ox, y - oy) < radius + ROVER_RADIUS
                        for ox, oy, radius in self.solid_circles())):
            self.collisions += 1
            self.stop("contact", now)
            return
        self.x, self.y = x, y
        if self.first_motion_at is None:
            self.first_motion_at = now
        if math.dist(self.path[-1], (x, y)) >= 0.035:
            self.path.append((x, y))
            self.path = self.path[-240:]

    def snapshot(self, now):
        return {
            "mode": self.mode, "motion": self.motion, "reason": self.reason,
            "box": [WIDTH, HEIGHT], "crate": CRATE if self.scenario["crate"] else None,
            "rover": [self.x, self.y, self.heading, ROVER_RADIUS],
            "path": self.path, "collisions": self.collisions, "first_motion_at": self.first_motion_at,
            "tof_mm": round(self.last_range * 1000) if self.tof_fresh(now) else None,
            "sample_age_ms": round((now - self.sampled_at) * 1000)
            if self.sampled_at is not None else None,
            "ir_blocked": self.ir, "scenario": self.scenario,
        }
