"""SIMULATED 2-D search arena: the successor of mission.CorridorScene (1-D).

Keeps CorridorScene's shape (observation / detections / apply) and reuses the
legacy web-sim geometry (ray vs circle, circular rover footprint). Adds oriented
boxes, circles, narrow passages, enclosures, moving obstacles, printed symbol
signs and bottles, distractors, occlusion, dark and slip zones, and scheduled
sensor / serial / camera faults. Deterministic for a given seed.

The planner receives only physical-equivalent data: `Observation` (forward
VL53L0X distance incl. `out_of_range`, MPU6050 gyro/tilt, KY-018 raw, KY-032),
`Detection`s from the forward camera, camera health and Pi-clock times. Pose,
obstacle and target positions are ground truth used for rendering and the
evaluator only. A simulated node gate mirrors firmware: FORWARD refused at
<= stop_mm or KY-032; turns only with the simulated commissioning profile.
Nothing here is evidence about the physical rover.
"""
import math
import random
from dataclasses import dataclass, field

from .interfaces import Detection, Motion, Observation, Sample
from .navigation import TERMINAL, NavConfig, ReactiveNavigationMission, TurnProfile

ROVER_RADIUS_MM = 120          # circular footprint (simulated)
TOF_MAX_MM = 2000
TOF_HALF_FOV_DEG = 12.5        # VL53L0X ~25 degree cone
KY032_RANGE_MM = 100
CAM_HALF_FOV_DEG = 31.1        # Pi camera v2 horizontal 62.2 degrees
CAM_RANGE_MM = 1800
SIGN_VIEW_DEG = 65             # printed face readable within this angle of its normal
MM_S_PER_PCT, DEG_S_PER_PCT = 5.0, 3.0
STOP_MM = 350
LABELS = ("green_circle", "red_triangle", "blue_square", "bottle", "unknown")

SIM_TURN_PROFILE = TurnProfile(commissioned=True, record_id="SIMULATED-circular-footprint",
                               simulated=True)


@dataclass(frozen=True)
class Circle:
    x: float
    y: float
    r: float


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    angle: float = 0.0


@dataclass(frozen=True)
class Mover:
    ax: float
    ay: float
    bx: float
    by: float
    r: float
    period_ms: int

    def at(self, t):
        phase = (t % self.period_ms) / self.period_ms
        k = 2 * phase if phase < 0.5 else 2 - 2 * phase
        return Circle(self.ax + (self.bx - self.ax) * k, self.ay + (self.by - self.ay) * k, self.r)


@dataclass(frozen=True)
class Thing:
    """A visual object. `label` is the true class; signs have a printed facing."""
    x: float
    y: float
    label: str
    kind: str = "sign"            # sign | bottle
    facing: float | None = None   # radians; None = visible from all sides
    r: float = 25.0


@dataclass(frozen=True)
class Zone:
    x: float
    y: float
    r: float
    kind: str                     # dark | slip | tilt


@dataclass(frozen=True)
class Fault:
    start_ms: int
    end_ms: int
    kind: str                     # tof_timeout | imu_disconnected | comm_stale | camera_error


@dataclass
class Scenario:
    seed: int
    name: str
    target: str
    start: tuple
    width: float = 4000.0
    height: float = 3000.0
    obstacles: list = field(default_factory=list)
    movers: list = field(default_factory=list)
    things: list = field(default_factory=list)
    zones: list = field(default_factory=list)
    faults: list = field(default_factory=list)
    simulated: bool = True


# ------------------------------------------------------------------ geometry
def _ray_circle(px, py, dx, dy, c):
    vx, vy = c.x - px, c.y - py
    proj = vx * dx + vy * dy
    lat2 = (vx * vx + vy * vy) - proj * proj
    if lat2 > c.r * c.r:
        return None
    t = proj - math.sqrt(c.r * c.r - lat2)
    return t if t >= 0 else (None if proj + math.sqrt(c.r * c.r - lat2) < 0 else 0.0)


def _ray_box(px, py, dx, dy, b):
    ca, sa = math.cos(-b.angle), math.sin(-b.angle)
    lx, ly = (px - b.x) * ca - (py - b.y) * sa, (px - b.x) * sa + (py - b.y) * ca
    ldx, ldy = dx * ca - dy * sa, dx * sa + dy * ca
    tmin, tmax = -math.inf, math.inf
    for p, d, half in ((lx, ldx, b.w / 2), (ly, ldy, b.h / 2)):
        if abs(d) < 1e-12:
            if abs(p) > half:
                return None
            continue
        t1, t2 = (-half - p) / d, (half - p) / d
        tmin, tmax = max(tmin, min(t1, t2)), min(tmax, max(t1, t2))
    if tmax < max(tmin, 0):
        return None
    return max(tmin, 0.0)


def _circle_hits_box(x, y, r, b):
    ca, sa = math.cos(-b.angle), math.sin(-b.angle)
    lx, ly = (x - b.x) * ca - (y - b.y) * sa, (x - b.x) * sa + (y - b.y) * ca
    qx, qy = max(-b.w / 2, min(lx, b.w / 2)), max(-b.h / 2, min(ly, b.h / 2))
    return (lx - qx) ** 2 + (ly - qy) ** 2 < r * r


class World:
    """Ground-truth simulation. Only observation()/camera() outputs reach the planner."""
    simulated = True

    def __init__(self, scenario, *, turn_enabled=True, stop_mm=STOP_MM):
        self.s, self.turn_enabled, self.stop_mm = scenario, turn_enabled, stop_mm
        self.rng = random.Random(scenario.seed * 7919 + 17)
        self.x, self.y, self.th = scenario.start
        self.gz = 0.0
        self.gyro_bias = self.rng.uniform(-0.004, 0.004)
        self.frame_id = 0
        self.frame_truth = {}
        self.collisions = self.node_interventions = self.struck_by_mover = 0
        self.distance_mm = 0.0
        self.path = [(self.x, self.y)]
        self._last_tof = None
        self._last_ky = False
        self._bump_until = -1
        self._mover_touching = False
        self._t = 0

    # ---------------------------------------------------------- environment
    def solids(self, t):
        return list(self.s.obstacles) + [m.at(t) for m in self.s.movers] + [
            Circle(th.x, th.y, th.r) for th in self.s.things]

    def _cast(self, px, py, ang, t, skip=None):
        dx, dy = math.cos(ang), math.sin(ang)
        best = math.inf
        for o in self.solids(t):
            if o is skip:
                continue
            d = _ray_circle(px, py, dx, dy, o) if isinstance(o, Circle) else _ray_box(px, py, dx, dy, o)
            if d is not None:
                best = min(best, d)
        for wall in ((0 - px) / dx if dx < -1e-12 else None, (self.s.width - px) / dx if dx > 1e-12 else None,
                     (0 - py) / dy if dy < -1e-12 else None, (self.s.height - py) / dy if dy > 1e-12 else None):
            if wall is not None:
                best = min(best, wall)
        return best

    def _overlaps(self, x, y, t):
        r = ROVER_RADIUS_MM
        if not (r <= x <= self.s.width - r and r <= y <= self.s.height - r):
            return True
        for o in self.solids(t):
            if isinstance(o, Circle):
                if math.hypot(x - o.x, y - o.y) < o.r + r:
                    return True
            elif _circle_hits_box(x, y, r, o):
                return True
        return False

    def _zone(self, kind):
        return any(z.kind == kind and math.hypot(self.x - z.x, self.y - z.y) < z.r for z in self.s.zones)

    def _fault(self, kind, t):
        return any(f.kind == kind and f.start_ms <= t < f.end_ms for f in self.s.faults)

    def _front(self):
        return (self.x + ROVER_RADIUS_MM * math.cos(self.th), self.y + ROVER_RADIUS_MM * math.sin(self.th))

    # -------------------------------------------------------------- sensors
    def observation(self, t):
        self._t = t
        if self._fault("comm_stale", t):
            bad = Sample(None, False, t, "stale")
            self._last_tof = None
            return Observation(bad, bad, bad, bad)
        fx, fy = self._front()
        rays = [self._cast(fx, fy, self.th + math.radians(TOF_HALF_FOV_DEG * k / 4), t)
                for k in range(-4, 5)]  # nearest return inside the ~25 degree cone
        true_d = min(rays)
        if self._fault("tof_timeout", t):
            dist = Sample(None, False, t, "timeout")
            self._last_tof = None
        elif true_d > TOF_MAX_MM:
            dist = Sample(None, False, t, "out_of_range")
            self._last_tof = None
        else:
            noisy = int(round(max(0.0, true_d + self.rng.gauss(0, 5 + 0.01 * true_d))))
            dist = Sample(min(noisy, 4000), True, t)
            self._last_tof = dist.value
        near = min(self._cast(fx, fy, self.th + math.radians(a), t) for a in (-15, 0, 15))
        self._last_ky = near <= KY032_RANGE_MM
        roll = 25.0 if self._zone("tilt") else self.rng.gauss(0, 0.3)
        if self._fault("imu_disconnected", t):
            motion = Sample(None, False, t, "disconnected")
        else:
            gz = self.gz + self.gyro_bias + self.rng.gauss(0, 0.01)
            ax = -6.0 if t <= self._bump_until else self.rng.gauss(0, 0.15)  # contact jolt (simulated)
            motion = Sample(Motion((ax, self.rng.gauss(0, 0.15), 9.81), (0.0, 0.0, gz), roll,
                                   self.rng.gauss(0, 0.3)), True, t)
        light = 3800 if self._zone("dark") else int(1400 + self.rng.gauss(0, 30))
        return Observation(dist, motion, Sample(light, True, t), Sample(self._last_ky, True, t))

    def camera(self, t):
        """-> (detections, frame_ms, camera_health). One frame per call."""
        if self._fault("camera_error", t):
            return (), None, "camera_error"
        self.frame_id += 1
        if self._zone("dark"):
            return (), t, "low_light"
        fx, fy = self._front()
        dets, truth = [], []
        for i, th in enumerate(self.s.things):
            vx, vy = th.x - fx, th.y - fy
            dist = math.hypot(vx, vy)
            if dist > CAM_RANGE_MM or dist < 1:
                continue
            bearing = math.degrees(math.atan2(vy, vx) - self.th)
            bearing = (bearing + 180) % 360 - 180
            if abs(bearing) > CAM_HALF_FOV_DEG:
                continue
            if th.facing is not None:
                view = math.degrees(math.atan2(-vy, -vx) - th.facing)
                if abs((view + 180) % 360 - 180) > SIGN_VIEW_DEG:
                    continue
            blocker = self._los_blocked(fx, fy, math.atan2(vy, vx), dist - th.r, t, th)
            if blocker or self.rng.random() > 0.92 - 0.3 * dist / CAM_RANGE_MM:
                continue
            label, conf = th.label, self.rng.uniform(0.72, 0.97) - 0.1 * dist / CAM_RANGE_MM
            if self.rng.random() < 0.04:  # classifier confusion (simulated)
                label = self.rng.choice([lb for lb in LABELS if lb != th.label])
                conf = self.rng.uniform(0.5, 0.8)
            cx = 320 + 320 * math.tan(math.radians(-bearing)) / math.tan(math.radians(CAM_HALF_FOV_DEG))
            half = max(4, int(40000 / dist))
            box = (int(max(0, cx - half)), int(max(0, 240 - half)), int(min(639, cx + half)), int(min(479, 240 + half)))
            dets.append(Detection(self.frame_id, label, round(conf, 3), box, 8.0, True))
            truth.append((i, label, th.label))
        self.frame_truth[self.frame_id] = truth
        return tuple(dets), t, "ok"

    def _los_blocked(self, px, py, ang, max_d, t, own):
        dx, dy = math.cos(ang), math.sin(ang)
        for o in self.solids(t):
            if isinstance(o, Circle) and (o.x, o.y, o.r) == (own.x, own.y, own.r):
                continue
            d = _ray_circle(px, py, dx, dy, o) if isinstance(o, Circle) else _ray_box(px, py, dx, dy, o)
            if d is not None and d < max_d:
                return True
        return False

    # ------------------------------------------------------------- actuation
    def apply(self, intent, dt_ms, t=None):
        """Simulated node gate + kinematics for one bounded command (TTL = one tick)."""
        t = self._t if t is None else t
        a = intent.action
        self.gz = 0.0
        if a == "STOP":
            return "stopped"
        if a == "FORWARD":
            if self._last_tof is None or self._last_tof <= self.stop_mm or self._last_ky:
                self.node_interventions += 1
                return "refused_unsafe"
        elif a in ("LEFT", "RIGHT"):
            if not self.turn_enabled:  # simulated commissioning; firmware turn gate is pending
                self.node_interventions += 1
                return "refused_turn"
        else:
            self.node_interventions += 1
            return "refused_action"
        steps = max(1, dt_ms // 20)
        h = dt_ms / 1000.0 / steps
        collided = False
        for k in range(steps):
            tk = t + k * 20
            if a == "FORWARD":
                v = MM_S_PER_PCT * intent.speed_pct
                if self._zone("slip"):
                    v *= 0.15  # wheels spin; chassis barely moves
                nx, ny = self.x + v * h * math.cos(self.th), self.y + v * h * math.sin(self.th)
                if self._overlaps(nx, ny, tk):
                    collided = True
                    break
                self.distance_mm += math.hypot(nx - self.x, ny - self.y)
                self.x, self.y = nx, ny
            else:
                w = math.radians(DEG_S_PER_PCT * intent.speed_pct) * (1 if a == "LEFT" else -1)
                nx = self.x + self.rng.gauss(0, 0.4)   # pivot drift (simulated)
                ny = self.y + self.rng.gauss(0, 0.4)
                if self._overlaps(nx, ny, tk):
                    nx, ny = self.x, self.y  # drift absorbed by the contact; circle rotates in place
                    if self._overlaps(nx, ny, tk):
                        collided = True
                        break
                self.x, self.y, self.th = nx, ny, (self.th + w * h) % math.tau
                self.gz = w
        if collided:
            self.collisions += 1
            self._bump_until = t + dt_ms + 100
        if math.dist(self.path[-1], (self.x, self.y)) >= 30:
            self.path.append((round(self.x), round(self.y)))
        return "collision" if collided else "moved"

    def mover_contact(self, t):
        """Count contact events (rising edges) caused by a moving obstacle reaching the rover."""
        touching = any(math.hypot(self.x - m.at(t).x, self.y - m.at(t).y) < m.r + ROVER_RADIUS_MM
                       for m in self.s.movers)
        if touching and not self._mover_touching:
            self.struck_by_mover += 1
        self._mover_touching = touching

    def target_visible_truth(self, frames):
        """Evaluator only: was the selected target truly seen in EVERY confirming frame?"""
        return bool(frames) and all(
            any(true == self.s.target and emitted == self.s.target
                for _, emitted, true in self.frame_truth.get(f, ())) for f in frames)


# ---------------------------------------------------------------- scenarios
SOLVABLE_KINDS = ("random", "narrow_passage", "enclosure", "distractors", "occluded", "dynamic",
                  "slip", "dark_patch")
FAULT_KINDS = ("missing_target", "wrong_targets_only", "tof_dropout_short", "tof_dropout_long",
               "comm_loss", "camera_error", "imu_loss")


def _free(sc, x, y, clearance, extra=()):
    if not (clearance <= x <= sc.width - clearance and clearance <= y <= sc.height - clearance):
        return False
    for o in list(sc.obstacles) + list(extra):
        if isinstance(o, Circle):
            if math.hypot(x - o.x, y - o.y) < o.r + clearance:
                return False
        elif _circle_hits_box(x, y, clearance, o):
            return False
    for th in sc.things:
        if math.hypot(x - th.x, y - th.y) < th.r + clearance:
            return False
    return True


def _place_thing(rng, sc, label, min_from_start=1200):
    sx, sy, _ = sc.start
    for _ in range(500):
        x, y = rng.uniform(250, sc.width - 250), rng.uniform(250, sc.height - 250)
        if math.hypot(x - sx, y - sy) < min_from_start or not _free(sc, x, y, 260):
            continue
        kind = "bottle" if label == "bottle" else "sign"
        to_center = math.atan2(sc.height / 2 - y, sc.width / 2 - x)
        facing = None if kind == "bottle" else to_center + rng.uniform(-1.0, 1.0)
        th = Thing(x, y, label, kind, facing, 35.0 if kind == "bottle" else 25.0)
        sc.things.append(th)
        return th
    return None


def _random_obstacles(rng, sc, n):
    sx, sy, _ = sc.start
    for _ in range(n * 40):
        if len(sc.obstacles) >= n:
            break
        x, y = rng.uniform(300, sc.width - 300), rng.uniform(300, sc.height - 300)
        if rng.random() < 0.45:
            o = Circle(x, y, rng.uniform(90, 240))
            reach = o.r
        else:
            o = Box(x, y, rng.uniform(150, 700), rng.uniform(100, 380), rng.uniform(0, math.pi))
            reach = math.hypot(o.w, o.h) / 2
        if math.hypot(x - sx, y - sy) < reach + 450:
            continue
        if not _free(sc, x, y, reach + 320):
            continue
        sc.obstacles.append(o)


def generate(seed, kind="random", width=4000.0, height=3000.0, *, target=None):
    """Seeded scenario. Coordinates scale with the arena (default 4.0 x 3.0 m)."""
    rng = random.Random(seed)
    W, H = float(width), float(height)
    targets = ("green_circle", "red_triangle", "blue_square", "bottle")
    if target is None:
        target = targets[seed % len(targets)]
    sc = Scenario(seed=seed, name=f"{kind}-{seed}", target=target, width=W, height=H,
                  start=(rng.uniform(350, 700), rng.uniform(0.17 * H, 0.83 * H), rng.uniform(-math.pi, math.pi)))
    kind_of = "bottle" if target == "bottle" else "sign"
    radius = 35.0 if target == "bottle" else 25.0
    if kind == "narrow_passage":
        gap_y = rng.uniform(0.3 * H, 0.7 * H)
        x = 0.5 * W
        sc.obstacles += [Box(x, gap_y / 2 - 200, 120, gap_y - 400),
                         Box(x, (gap_y + H) / 2 + 200, 120, H - gap_y - 400)]
    elif kind == "enclosure":
        cx, cy = rng.uniform(0.65 * W, 0.82 * W), rng.uniform(0.33 * H, 0.67 * H)
        sc.obstacles += [Box(cx, cy - 550, 900, 100), Box(cx, cy + 550, 900, 100), Box(cx + 450, cy, 100, 1200)]
    scale = W * H / 12e6
    n = rng.randint(2, 4) if kind in ("narrow_passage", "enclosure") else rng.randint(4, 8)
    _random_obstacles(rng, sc, max(1, round(n * scale)))
    if kind == "enclosure":
        cx, cy = sc.obstacles[0].x, (sc.obstacles[0].y + sc.obstacles[1].y) / 2
        facing = None if target == "bottle" else math.pi + rng.uniform(-0.5, 0.5)
        sc.things.append(Thing(cx + 250, cy, target, kind_of, facing, radius))
    elif kind == "narrow_passage":
        sx, sy = rng.uniform(0.68 * W, 0.9 * W), 0.5 * H
        for _ in range(200):
            sy = rng.uniform(400, H - 400)
            if _free(sc, sx, sy, 260):
                break
        sc.things.append(Thing(sx, sy, target, kind_of,
                               None if target == "bottle" else math.pi + rng.uniform(-0.6, 0.6), radius))
    elif kind not in ("missing_target", "wrong_targets_only"):
        _place_thing(rng, sc, target, min_from_start=0.3 * W)
    n_distractors = {"distractors": 4, "wrong_targets_only": 4}.get(kind, rng.randint(1, 2))
    others = [lb for lb in LABELS if lb != target]
    for _ in range(n_distractors):
        _place_thing(rng, sc, rng.choice(others), min_from_start=600)
    if kind == "occluded" and sc.things:
        th = sc.things[0]
        sc.obstacles.append(Box(th.x + 300 * math.cos(th.facing or 0), th.y + 300 * math.sin(th.facing or 0),
                                90, 260, (th.facing or 0)))
    if kind == "dynamic":
        y = rng.uniform(0.27 * H, 0.73 * H)
        sc.movers.append(Mover(0.37 * W, y, 0.8 * W, y, 130, 30000))
    if kind == "slip":
        sx, sy, sth = sc.start
        sc.zones.append(Zone(sx + 450 * math.cos(sth), sy + 450 * math.sin(sth), 220, "slip"))
    if kind == "dark_patch":
        for _ in range(100):
            x, y = rng.uniform(0.2 * W, 0.9 * W), rng.uniform(0.13 * H, 0.87 * H)
            if all(math.hypot(x - th.x, y - th.y) > 900 for th in sc.things) and math.hypot(
                    x - sc.start[0], y - sc.start[1]) > 1100:
                sc.zones.append(Zone(x, y, 350, "dark"))
                break
    faults = {"tof_dropout_short": [Fault(3000, 3300, "tof_timeout")],
              "tof_dropout_long": [Fault(3000, 6000, "tof_timeout")],
              "comm_loss": [Fault(4000, 6000, "comm_stale")],
              "camera_error": [Fault(4000, 4600, "camera_error")],
              "imu_loss": [Fault(4000, 6000, "imu_disconnected")]}
    sc.faults += faults.get(kind, [])
    return sc


# ------------------------------------------------------------------ episodes
@dataclass
class EpisodeResult:
    scenario: str
    seed: int
    target: str
    target_present: bool
    state: str
    reason: str
    success: bool
    incorrect_completion: bool
    collisions: int
    struck_by_mover: int
    node_interventions: int
    safety_interventions: int
    recoveries: int
    scans: int
    rejected_candidates: int
    time_ms: int
    distance_mm: float
    path: list
    simulated: bool = True


class _Clock:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


def run_episode(scenario, *, turn=SIM_TURN_PROFILE, config=None, dt_ms=100, max_ms=None,
                turn_enabled=True, on_transition=None):
    """Run the simulated loop; report transitions before applying their intent."""
    config = config or NavConfig()
    world = World(scenario, turn_enabled=turn_enabled)
    clock = _Clock()
    mission = ReactiveNavigationMission(clock, config, turn=turn, rng=random.Random(scenario.seed + 101))
    mission.select(scenario.target)
    mission.start()
    limit = config.search_timeout_ms + 1000 if max_ms is None else max_ms
    previous_state = None
    while clock.t + dt_ms <= limit:
        clock.t += dt_ms
        o = world.observation(clock.t)
        dets, frame_ms, health = world.camera(clock.t)
        update = mission.step(o, dets, health, frame_ms=frame_ms, observation_ms=clock.t)
        if on_transition is not None and update.state != previous_state:
            on_transition(clock.t, update, (world.x, world.y), o.distance)
        previous_state = update.state
        world.apply(update.intent, dt_ms, clock.t)
        world.mover_contact(clock.t)
        if update.state in TERMINAL:
            break
    complete = mission.state == "MISSION_COMPLETE"
    true_hit = complete and world.target_visible_truth(mission.confirmed_frames)
    present = any(th.label == scenario.target for th in scenario.things)
    return EpisodeResult(
        scenario=scenario.name, seed=scenario.seed, target=scenario.target, target_present=present,
        state=mission.state, reason=mission.reason, success=bool(true_hit),
        incorrect_completion=complete and not true_hit, collisions=world.collisions,
        struck_by_mover=world.struck_by_mover, node_interventions=world.node_interventions,
        safety_interventions=mission.safety_interventions, recoveries=mission.recoveries,
        scans=mission.scans, rejected_candidates=mission.rejected_candidates, time_ms=clock.t,
        distance_mm=round(world.distance_mm, 1), path=list(world.path))


def summarize(results):
    n = len(results) or 1
    done = [r for r in results if r.success]
    return {
        "episodes": len(results),
        "target_discovery_success_rate": round(len(done) / n, 3),
        "success_without_collision_rate": round(sum(r.success and r.collisions == 0 for r in results) / n, 3),
        "incorrect_completion_rate": round(sum(r.incorrect_completion for r in results) / n, 3),
        "collisions": sum(r.collisions for r in results),
        "struck_by_moving_obstacle": sum(r.struck_by_mover for r in results),
        "mean_completion_time_s": round(sum(r.time_ms for r in done) / len(done) / 1000, 1) if done else None,
        "mean_distance_m": round(sum(r.distance_mm for r in results) / n / 1000, 2),
        "recoveries": sum(r.recoveries for r in results),
        "safety_interventions": sum(r.safety_interventions for r in results),
        "node_gate_interventions": sum(r.node_interventions for r in results),
        "search_timeout_rate": round(sum(r.state == "SEARCH_TIMEOUT" for r in results) / n, 3),
        "outcomes": {s: sum(r.state == s for r in results) for s in sorted({r.state for r in results})},
        "simulated": True,
    }
