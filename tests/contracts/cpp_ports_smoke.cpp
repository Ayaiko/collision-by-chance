#include "../../firmware/rover_v1/include/ports.hpp"
#include <cassert>
using namespace rover_v1;
struct FakeDistance final : DistanceSensor {
    Sample<std::uint16_t> read() override { return {true, 100, 800, Fault::None}; }
};
struct FakeMotor final : MotorDriver {
    MotorState s{};
    void disable() override { s = {}; }
    bool apply(Action action, std::uint8_t speed_pct) override {
        if (action == Action::Stop) { disable(); return true; }
        if (speed_pct == 0 || speed_pct > 100) return false;
        s = {action, true}; return true;
    }
    MotorState state() const override { return s; }
};
int main() {
    FakeDistance distance;
    DistanceSensor& port = distance;
    auto sample = port.read();
    assert(sample.valid && sample.sample_ms == 100 && sample.value == 800);
    FakeMotor motor;
    MotorDriver& motor_port = motor;
    assert(!motor_port.state().enabled && motor_port.state().applied == Action::Stop);
    // No GPIO: the fake merely verifies interface substitution and default disabled state.
    motor_port.disable();
    assert(!motor_port.state().enabled);
}
