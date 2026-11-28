#include "../include/safety.hpp"

#include <cmath>
#include <cstring>

namespace rover_v1 {
namespace {
template <class T> bool fresh(const Sample<T>& s, Millis now, Millis stale) {
    return s.valid && s.fault == Fault::None && s.sample_ms <= now && now - s.sample_ms < stale;
}
void copy_id(char* dst, const char* src) {
    std::size_t n = std::strlen(src);
    if (n > kMaxIdLength) n = kMaxIdLength;
    std::memcpy(dst, src, n);
    dst[n] = '\0';
}
}  // namespace

const char* to_string(Result r) {
    switch (r) {
        case Result::ArmedNoMotion: return "armed_no_motion";
        case Result::Accepted: return "accepted";
        case Result::OldInput: return "old_input";
        case Result::OperatorStop: return "operator_stop";
        case Result::Malformed: return "malformed";
        case Result::InvalidSession: return "invalid_session";
        case Result::UnsafeOrStale: return "unsafe_or_stale";
        case Result::WrongBoot: return "wrong_boot";
        case Result::MovementNotPermitted: return "movement_not_permitted";
        case Result::LeaseExpired: return "lease_expired";
        case Result::LinkLost: return "link_lost";
        case Result::DriverFault: return "driver_fault";
        case Result::Ok: return "ok";
    }
    return "invalid";
}

SafetyController::SafetyController(MotorDriver& motor, const char* boot_id, SafetyConfig config)
    : motor_(motor), cfg_(config) {
    copy_id(boot_id_, boot_id);
    motor_.disable();  // safe boot regardless of driver's prior state
}

Result SafetyController::stop(Result why) {
    if (have_sample_) arm_after_seq_ = sample_seq_;
    motor_.disable();
    action_ = Action::Stop;
    session_[0] = '\0';
    have_deadline_ = false;
    return why;
}

void SafetyController::observe(const Snapshot& snapshot, std::uint64_t seq, Millis now) {
    if (have_sample_ && seq <= sample_seq_) return;  // never move backwards
    sample_ = snapshot;
    sample_seq_ = seq;
    sample_at_ = now;
    have_sample_ = true;
    recent_seq_[recent_next_] = seq;
    recent_at_[recent_next_] = now;
    recent_next_ = (recent_next_ + 1) % kRecent;
    tick(now);
}

bool SafetyController::recent(std::uint64_t seq, Millis now) const {
    for (std::size_t i = 0; i < kRecent; ++i)
        if (recent_seq_[i] == seq && seq != 0 && recent_at_[i] <= now && now - recent_at_[i] < cfg_.stale_ms)
            return true;
    return false;
}

bool SafetyController::clear(Millis now) const {
    if (!have_sample_ || sample_at_ > now || now - sample_at_ >= cfg_.stale_ms) return false;
    const Snapshot& s = sample_;
    if (!fresh(s.distance, now, cfg_.stale_ms) || !fresh(s.obstacle, now, cfg_.stale_ms) ||
        !fresh(s.motion, now, cfg_.stale_ms))
        return false;  // light is advisory only
    const Motion& m = s.motion.value;
    if (!m.roll_valid || !m.pitch_valid || !std::isfinite(m.roll_deg) || !std::isfinite(m.pitch_deg) ||
        std::fabs(m.roll_deg) > cfg_.max_tilt_deg || std::fabs(m.pitch_deg) > cfg_.max_tilt_deg)
        return false;
    return s.distance.value > cfg_.stop_mm && !s.obstacle.value;
}

bool SafetyController::session_used(const char* id) const {
    for (std::size_t i = 0; i < kSessionHistory; ++i)
        if (used_[i][0] != '\0' && std::strcmp(used_[i], id) == 0) return true;
    return false;
}

Result SafetyController::tick(Millis now) {
    if (session_active()) {
        if (!have_deadline_ || now >= deadline_) return stop(Result::LeaseExpired);
        if (!clear(now)) return stop(Result::UnsafeOrStale);
    }
    return Result::Ok;
}

Result SafetyController::receive_malformed(Millis) { return stop(Result::Malformed); }
Result SafetyController::link_lost(Millis) { return stop(Result::LinkLost); }

Result SafetyController::receive(const Command& c, Millis now) {
    if (c.type == CommandType::Stop) return stop(Result::OperatorStop);
    tick(now);
    if (std::strcmp(c.boot_id, boot_id_) != 0) return stop(Result::WrongBoot);
    if (!clear(now) || !recent(c.observed_seq, now)) return stop(Result::UnsafeOrStale);

    if (c.type == CommandType::Arm) {
        if (session_active() || session_used(c.session_id) || c.observed_seq <= arm_after_seq_)
            return stop(Result::InvalidSession);
        copy_id(session_, c.session_id);
        copy_id(used_[used_next_], c.session_id);
        used_next_ = (used_next_ + 1) % kSessionHistory;
        last_cmd_seq_ = c.seq;
        deadline_ = now + kMaxTtlMs;
        have_deadline_ = true;
        return Result::ArmedNoMotion;  // arming never moves the motor
    }

    if (!session_active() || std::strcmp(c.session_id, session_) != 0) return stop(Result::InvalidSession);
    if (c.seq <= last_cmd_seq_) return Result::OldInput;  // duplicates never renew the lease
    if (c.action != Action::Forward || c.speed_pct > cfg_.max_speed_pct || c.speed_pct == 0)
        return stop(Result::MovementNotPermitted);       // first bench policy: forward only
    if (!motor_.apply(c.action, c.speed_pct)) return stop(Result::DriverFault);
    last_cmd_seq_ = c.seq;
    deadline_ = now + (c.ttl_ms <= kMaxTtlMs ? c.ttl_ms : kMaxTtlMs);
    have_deadline_ = true;
    action_ = c.action;
    return Result::Accepted;
}

}  // namespace rover_v1
