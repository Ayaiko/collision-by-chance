#pragma once
// Node-local safety controller (portable C++17, no GPIO). The ONLY caller of
// MotorDriver::apply. Mirrors gateway/rover_v1/safety_reference.py (the test
// oracle) with bounded storage. Thresholds are uncalibrated bench examples.
// This is not a certified safety function; a physical cutoff is still required.
#include <cstddef>
#include <cstdint>

#include "ports.hpp"
#include "wire.hpp"

namespace rover_v1 {

struct SafetyConfig {
    Millis stale_ms{300};
    std::uint16_t stop_mm{350};
    std::uint8_t max_speed_pct{25};
    float max_tilt_deg{15.0f};
};

enum class Result : std::uint8_t {
    ArmedNoMotion, Accepted, OldInput, OperatorStop, Malformed, InvalidSession,
    UnsafeOrStale, WrongBoot, MovementNotPermitted, LeaseExpired, LinkLost, DriverFault, Ok,
};
const char* to_string(Result r);

class SafetyController {
public:
    SafetyController(MotorDriver& motor, const char* boot_id, SafetyConfig config = {});

    // Record the snapshot this node just emitted as telemetry `seq` at node time `now`.
    void observe(const Snapshot& snapshot, std::uint64_t seq, Millis now);
    Result receive(const Command& command, Millis now);
    Result receive_malformed(Millis now);  // decoder error: fail closed
    Result link_lost(Millis now);          // serial silence / USB reset
    Result tick(Millis now);               // call every loop iteration

    Action applied() const { return action_; }
    bool session_active() const { return session_[0] != '\0'; }

private:
    static constexpr std::size_t kRecent = 16;
    static constexpr std::size_t kSessionHistory = 8;

    Result stop(Result why);
    bool clear(Millis now) const;
    bool recent(std::uint64_t seq, Millis now) const;
    bool session_used(const char* id) const;

    MotorDriver& motor_;
    char boot_id_[kMaxIdLength + 1]{};
    SafetyConfig cfg_;
    Action action_{Action::Stop};
    char session_[kMaxIdLength + 1]{};
    char used_[kSessionHistory][kMaxIdLength + 1]{};
    std::size_t used_next_{0};
    bool have_deadline_{false};
    Millis deadline_{0};
    std::uint64_t last_cmd_seq_{0};
    bool have_sample_{false};
    Snapshot sample_{};
    std::uint64_t sample_seq_{0};
    Millis sample_at_{0};
    std::uint64_t arm_after_seq_{0};
    std::uint64_t recent_seq_[kRecent]{};
    Millis recent_at_[kRecent]{};
    std::size_t recent_next_{0};
};

}  // namespace rover_v1
