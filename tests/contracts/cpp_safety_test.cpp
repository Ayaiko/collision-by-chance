// Native C++17 tests of the node safety controller. Each case mirrors a case in
// tests/contracts/test_v1.py::GateTests (the Python reference oracle) so both
// implementations are held to the same behaviour. Fake motor only; no GPIO.
#include "../../firmware/rover_v1/include/safety.hpp"

#include <cstdio>
#include <cstring>
#include <initializer_list>

using namespace rover_v1;

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { ++failures; std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); } } while (0)

struct FakeMotor final : MotorDriver {
    MotorState s{};
    int apply_calls = 0;
    int disable_calls = 0;
    bool fail_apply = false;
    void disable() override { s = {}; ++disable_calls; }
    bool apply(Action action, std::uint8_t) override {
        ++apply_calls;
        if (fail_apply) return false;
        s = {action, action != Action::Stop};
        return true;
    }
    MotorState state() const override { return s; }
};

static Snapshot clear_snapshot(Millis t) {
    Snapshot s;
    s.distance = {true, t, 800, Fault::None};
    Motion m; m.accel_ms2[2] = 9.81f; m.roll_valid = m.pitch_valid = true;
    s.motion = {true, t, m, Fault::None};
    s.light = {true, t, 1400, Fault::None};
    s.obstacle = {true, t, false, Fault::None};
    return s;
}

static Command arm(std::uint64_t seq = 1, std::uint64_t observed = 1, const char* session = "s1", const char* boot = "boot1") {
    Command c; c.type = CommandType::Arm;
    std::strcpy(c.boot_id, boot); std::strcpy(c.session_id, session);
    std::snprintf(c.command_id, sizeof c.command_id, "c%llu", static_cast<unsigned long long>(seq));
    c.seq = seq; c.observed_seq = observed;
    return c;
}
static Command drive(std::uint64_t seq = 2, std::uint64_t observed = 1, Action a = Action::Forward,
                     std::uint8_t speed = 20, const char* session = "s1", const char* boot = "boot1") {
    Command c = arm(seq, observed, session, boot);
    c.type = CommandType::Drive; c.action = a; c.speed_pct = speed; c.ttl_ms = 300;
    return c;
}
static Command stop_cmd() { Command c; c.type = CommandType::Stop; std::strcpy(c.command_id, "stop1"); return c; }

struct Rig {
    FakeMotor motor;
    SafetyController g{motor, "boot1"};
    Rig() { g.observe(clear_snapshot(1000), 1, 1000); }
    void armed() { CHECK(g.receive(arm(), 1000) == Result::ArmedNoMotion); }
    void driving() { armed(); CHECK(g.receive(drive(), 1010) == Result::Accepted); }
    bool stopped() const { return g.applied() == Action::Stop && !motor.state().enabled; }
};

int main() {
    { Rig r; CHECK(r.stopped()); CHECK(!r.g.session_active()); CHECK(r.motor.disable_calls >= 1); CHECK(r.motor.apply_calls == 0); }  // boot idle
    { Rig r; CHECK(r.g.receive(drive(), 1000) == Result::InvalidSession); CHECK(r.stopped()); }                // no motion before arm
    { Rig r; r.armed(); CHECK(r.stopped()); CHECK(r.motor.apply_calls == 0); }                                // arm without motion
    { Rig r; r.driving(); CHECK(r.g.applied() == Action::Forward && r.motor.state().enabled);
      r.g.observe(clear_snapshot(1100), 2, 1100); r.g.tick(1310); CHECK(r.stopped()); CHECK(!r.g.session_active()); }  // lease timeout
    { Rig r; r.driving(); r.g.tick(1300); CHECK(r.stopped()); }                                               // stale sensors
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1020); s.obstacle.value = true; r.g.observe(s, 2, 1020); CHECK(r.stopped()); }   // IR obstacle
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1020); s.distance.value = 100; r.g.observe(s, 2, 1020); CHECK(r.stopped()); }     // wall
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1020); s.motion.value.pitch_deg = 16; r.g.observe(s, 2, 1020); CHECK(r.stopped()); }  // slope
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1020); s.motion.value.roll_valid = false; r.g.observe(s, 2, 1020); CHECK(r.stopped()); }  // angle unavailable
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1020); s.distance = {false, 1020, 0, Fault::Timeout}; r.g.observe(s, 2, 1020); CHECK(r.stopped()); }  // invalid distance
    { Rig r; r.driving(); int applies = r.motor.apply_calls;                                                  // duplicate seq never renews lease
      CHECK(r.g.receive(drive(), 1100) == Result::OldInput); CHECK(r.motor.apply_calls == applies);
      r.g.observe(clear_snapshot(1200), 2, 1200); r.g.tick(1310); CHECK(r.stopped()); }
    { Rig r; r.driving(); CHECK(r.g.receive(drive(3, 1, Action::Forward, 20, "s1", "old"), 1020) == Result::WrongBoot); CHECK(r.stopped()); }
    { Rig r; r.driving(); CHECK(r.g.receive(drive(3, 1, Action::Forward, 20, "wrong"), 1020) == Result::InvalidSession); CHECK(r.stopped()); }
    { Rig r; r.driving(); CHECK(r.g.receive(stop_cmd(), 1020) == Result::OperatorStop); CHECK(r.stopped()); CHECK(!r.g.session_active()); }
    { Rig r; r.driving(); r.g.receive(stop_cmd(), 1020); CHECK(r.g.receive(arm(3, 1, "s2"), 1030) == Result::InvalidSession); }  // pre-stop observation
    { Rig r; r.driving(); r.g.receive(stop_cmd(), 1020); r.g.observe(clear_snapshot(1030), 2, 1030);
      CHECK(r.g.receive(arm(1, 2, "s2"), 1031) == Result::ArmedNoMotion); CHECK(r.stopped()); }               // new session needs new observation
    { Rig r; r.driving(); r.g.receive(stop_cmd(), 1020); r.g.observe(clear_snapshot(1030), 2, 1030);
      CHECK(r.g.receive(arm(1, 2, "s1"), 1031) == Result::InvalidSession); }                                   // old session not reused
    for (Action a : {Action::Left, Action::Right, Action::Reverse}) {
        Rig r; r.armed(); CHECK(r.g.receive(drive(2, 1, a), 1010) == Result::MovementNotPermitted); CHECK(r.stopped()); }
    { Rig r; r.armed(); CHECK(r.g.receive(drive(2, 1, Action::Forward, 50), 1010) == Result::MovementNotPermitted); CHECK(r.stopped()); }
    { Rig r; r.armed(); r.g.observe(clear_snapshot(1020), 2, 1020); CHECK(r.g.receive(drive(2, 1), 1021) == Result::Accepted); }  // recent, not only latest
    { Rig r; r.driving(); CHECK(r.g.receive_malformed(1020) == Result::Malformed); CHECK(r.stopped()); }
    { Rig r; r.driving(); Snapshot s = clear_snapshot(1300); s.distance.sample_ms = 1000; r.g.observe(s, 2, 1300); CHECK(r.stopped()); }  // fresh frame, stale sample
    { Rig r; r.driving(); r.g.observe(clear_snapshot(1200), 2, 1200); r.g.receive(drive(3, 1), 1300); CHECK(r.stopped()); }  // stale observed seq
    // Node-only cases beyond the oracle:
    { Rig r; r.driving(); CHECK(r.g.link_lost(1020) == Result::LinkLost); CHECK(r.stopped()); CHECK(!r.g.session_active()); }
    { Rig r; r.armed(); r.motor.fail_apply = true; CHECK(r.g.receive(drive(), 1010) == Result::DriverFault); CHECK(r.stopped()); }
    { Rig r; CHECK(r.g.receive(arm(1, 99), 1000) == Result::UnsafeOrStale); }                                  // unknown observed seq
    { Rig r; r.armed(); CHECK(r.g.receive(arm(2, 1, "s3"), 1005) == Result::InvalidSession); }                // second arm while armed
    { FakeMotor m; m.s = {Action::Forward, true}; SafetyController g(m, "boot1"); CHECK(!m.state().enabled); }  // constructor disables

    if (failures) { std::printf("cpp_safety_test: %d failure(s)\n", failures); return 1; }
    std::printf("cpp_safety_test: PASS\n");
    return 0;
}
