#include "../include/wire.hpp"

#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace rover_v1 {
namespace {

bool id_char(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
           c == '_' || c == '.' || c == ':' || c == '-';
}

bool valid_id(const char* s, std::size_t max_len) {
    if (s == nullptr || *s == '\0') return false;
    std::size_t n = 0;
    for (; s[n] != '\0'; ++n) {
        if (n >= max_len || !id_char(s[n])) return false;
    }
    return true;
}

bool valid_counter(std::uint64_t v, bool allow_zero) {
    return (allow_zero || v >= 1) && v <= kMaxCounter;
}

// Append-only writer that fails instead of truncating.
class Writer {
public:
    Writer(char* out, std::size_t cap) : out_(out), cap_(cap) {}
    bool ok() const { return ok_; }
    std::size_t size() const { return n_; }

    void raw(const char* s) {
        std::size_t len = std::strlen(s);
        if (!ok_ || n_ + len > cap_) { ok_ = false; return; }
        std::memcpy(out_ + n_, s, len);
        n_ += len;
    }
    void str(const char* s) { raw("\""); raw(s); raw("\""); }
    void str_or_null(const char* s) { if (s) str(s); else raw("null"); }
    void boolean(bool b) { raw(b ? "true" : "false"); }
    void u64(std::uint64_t v) {
        char b[24];
        std::snprintf(b, sizeof b, "%" PRIu64, v);
        raw(b);
    }
    // Shortest-ish float32 text: %.7g, with ".0" appended to integral values so
    // the output matches Python's json float formatting for fixture values.
    void f32(float v) {
        if (!std::isfinite(v)) { ok_ = false; return; }
        char b[32];
        std::snprintf(b, sizeof b, "%.7g", static_cast<double>(v));
        if (!std::strpbrk(b, ".e")) std::strncat(b, ".0", sizeof b - std::strlen(b) - 1);
        raw(b);
    }
    void key(const char* k) { raw("\""); raw(k); raw("\":"); }

private:
    char* out_;
    std::size_t cap_;
    std::size_t n_{0};
    bool ok_{true};
};

void header(Writer& w, const char* device_id, const char* boot_id, std::uint64_t seq,
            std::uint64_t uptime_ms, const char* type) {
    w.raw("{\"v\":1,");
    w.key("device_id"); w.str(device_id); w.raw(",");
    w.key("boot_id"); w.str(boot_id); w.raw(",");
    w.key("seq"); w.u64(seq); w.raw(",");
    w.key("uptime_ms"); w.u64(uptime_ms); w.raw(",");
    w.key("type"); w.str(type);
}

bool header_ok(const char* device_id, const char* boot_id, std::uint64_t seq, std::uint64_t uptime) {
    return valid_id(device_id, kMaxIdLength) && valid_id(boot_id, kMaxIdLength) &&
           valid_counter(seq, false) && valid_counter(uptime, true);
}

std::size_t finish(Writer& w) {
    w.raw("\n");
    if (!w.ok() || w.size() > kMaxLineBytes + 1) return 0;
    return w.size();
}

template <class T> bool sample_consistent(const Sample<T>& s, std::uint64_t uptime) {
    if (!valid_counter(s.sample_ms, true) || s.sample_ms > uptime) return false;
    return s.valid ? s.fault == Fault::None : s.fault != Fault::None;
}

template <class T, class F> void sample(Writer& w, const char* name, const Sample<T>& s, F value) {
    w.key(name);
    w.raw("{\"valid\":"); w.boolean(s.valid);
    w.raw(",\"sample_ms\":"); w.u64(s.sample_ms);
    w.raw(",\"value\":");
    if (s.valid) value(s.value); else w.raw("null");
    w.raw(",\"reason\":");
    w.str_or_null(s.valid ? nullptr : fault_reason(s.fault));
    w.raw("}");
}

}  // namespace

const char* fault_reason(Fault f) {
    switch (f) {
        case Fault::None: return nullptr;
        case Fault::Timeout: return "timeout";
        case Fault::OutOfRange: return "out_of_range";
        case Fault::Disconnected: return "disconnected";
        case Fault::Invalid: return "invalid";
        case Fault::NotCalibrated: return "not_calibrated";
    }
    return "invalid";
}

const char* action_name(Action a) {
    switch (a) {
        case Action::Stop: return "STOP";
        case Action::Forward: return "FORWARD";
        case Action::Left: return "LEFT";
        case Action::Right: return "RIGHT";
        case Action::Reverse: return "REVERSE";
    }
    return "STOP";
}

std::size_t encode_hello(const Hello& m, char* out, std::size_t cap) {
    if (!header_ok(m.device_id, m.boot_id, m.seq, m.uptime_ms)) return 0;
    Writer w(out, cap);
    header(w, m.device_id, m.boot_id, m.seq, m.uptime_ms, "hello");
    w.raw(",\"motor_enabled\":false}");
    return finish(w);
}

std::size_t encode_telemetry(const Telemetry& m, char* out, std::size_t cap) {
    if (!header_ok(m.device_id, m.boot_id, m.seq, m.uptime_ms)) return 0;
    const Snapshot& s = m.snapshot;
    if (!sample_consistent(s.distance, m.uptime_ms) || !sample_consistent(s.motion, m.uptime_ms) ||
        !sample_consistent(s.light, m.uptime_ms) || !sample_consistent(s.obstacle, m.uptime_ms))
        return 0;
    if (s.distance.valid && s.distance.value > kMaxDistanceMm) return 0;
    if (s.light.valid && s.light.value > kMaxLightRaw) return 0;

    Writer w(out, cap);
    header(w, m.device_id, m.boot_id, m.seq, m.uptime_ms, "telemetry");
    w.raw(",\"simulated\":"); w.boolean(m.simulated);
    w.raw(",\"samples\":{");
    sample(w, "distance", s.distance, [&](std::uint16_t v) { w.u64(v); });
    w.raw(",");
    sample(w, "motion", s.motion, [&](const Motion& v) {
        static const char* const accel[] = {"accel_x_ms2", "accel_y_ms2", "accel_z_ms2"};
        static const char* const gyro[] = {"gyro_x_rad_s", "gyro_y_rad_s", "gyro_z_rad_s"};
        w.raw("{");
        for (int i = 0; i < 3; ++i) { w.key(accel[i]); w.f32(v.accel_ms2[i]); w.raw(","); }
        for (int i = 0; i < 3; ++i) { w.key(gyro[i]); w.f32(v.gyro_rad_s[i]); w.raw(","); }
        w.key("roll_deg"); if (v.roll_valid) w.f32(v.roll_deg); else w.raw("null");
        w.raw(",");
        w.key("pitch_deg"); if (v.pitch_valid) w.f32(v.pitch_deg); else w.raw("null");
        w.raw("}");
    });
    w.raw(",");
    sample(w, "light", s.light, [&](std::uint16_t v) { w.u64(v); });
    w.raw(",");
    sample(w, "obstacle", s.obstacle, [&](bool v) { w.boolean(v); });
    w.raw("}}");
    return finish(w);
}

std::size_t encode_status(const Status& m, char* out, std::size_t cap) {
    if (!header_ok(m.device_id, m.boot_id, m.seq, m.uptime_ms)) return 0;
    if (m.command_id && !valid_id(m.command_id, kMaxIdLength)) return 0;
    if (m.session_id && !valid_id(m.session_id, kMaxIdLength)) return 0;
    if (!valid_id(m.reason, 96)) return 0;
    if ((m.actual_action == Action::Stop) == m.motor_enabled) return 0;  // inconsistent
    if (m.motor_enabled && m.session_id == nullptr) return 0;             // unarmed motion
    Writer w(out, cap);
    header(w, m.device_id, m.boot_id, m.seq, m.uptime_ms, "status");
    w.raw(","); w.key("command_id"); w.str_or_null(m.command_id);
    w.raw(","); w.key("session_id"); w.str_or_null(m.session_id);
    w.raw(","); w.key("accepted"); w.boolean(m.accepted);
    w.raw(","); w.key("actual_action"); w.str(action_name(m.actual_action));
    w.raw(","); w.key("motor_enabled"); w.boolean(m.motor_enabled);
    w.raw(","); w.key("reason"); w.str(m.reason);
    w.raw("}");
    return finish(w);
}

// ----------------------------------------------------------------- decoding
namespace {

enum Field : std::uint16_t {
    F_V = 1 << 0, F_TYPE = 1 << 1, F_BOOT = 1 << 2, F_SESSION = 1 << 3, F_COMMAND = 1 << 4,
    F_SEQ = 1 << 5, F_OBSERVED = 1 << 6, F_ACTION = 1 << 7, F_SPEED = 1 << 8, F_TTL = 1 << 9,
};

struct Token {
    bool is_string{false};
    char text[kMaxIdLength + 1]{};  // string value (validated identifier charset)
    bool too_long{false};
    std::uint64_t number{0};
};

class Parser {
public:
    Parser(const char* s, std::size_t n) : s_(s), n_(n) {}
    void ws() { while (i_ < n_ && (s_[i_] == ' ' || s_[i_] == '\t' || s_[i_] == '\r' || s_[i_] == '\n')) ++i_; }
    bool eat(char c) { ws(); if (i_ < n_ && s_[i_] == c) { ++i_; return true; } return false; }
    bool at_end() { ws(); return i_ == n_; }
    char peek() { ws(); return i_ < n_ ? s_[i_] : '\0'; }

    // Strings: no escapes, printable ASCII only. Longer-than-id strings are
    // consumed but flagged so unknown keys / bad values still parse to an error.
    DecodeError string(char* out, std::size_t cap, bool& too_long) {
        if (!eat('"')) return DecodeError::Syntax;
        std::size_t len = 0;
        too_long = false;
        while (i_ < n_) {
            char c = s_[i_++];
            if (c == '"') { out[len < cap ? len : cap - 1] = '\0'; return DecodeError::None; }
            if (c == '\\' || static_cast<unsigned char>(c) < 0x20 || static_cast<unsigned char>(c) > 0x7e)
                return DecodeError::BadIdentifier;
            if (len + 1 < cap) out[len] = c; else too_long = true;
            ++len;
        }
        return DecodeError::Syntax;
    }

    // Value: string or non-negative integer token. Anything else is WrongType,
    // but we must still reject structurally invalid JSON as Syntax.
    DecodeError value(Token& t) {
        char c = peek();
        if (c == '"') { t.is_string = true; return string(t.text, sizeof t.text, t.too_long); }
        if (c == '-' || (c >= '0' && c <= '9')) return number(t);
        if (c == '{' || c == '[' || c == 't' || c == 'f' || c == 'n') return DecodeError::WrongType;
        return DecodeError::Syntax;
    }

private:
    DecodeError number(Token& t) {
        std::size_t start = i_;
        bool negative = s_[i_] == '-';
        if (negative) ++i_;
        if (i_ >= n_ || s_[i_] < '0' || s_[i_] > '9') return DecodeError::Syntax;
        if (s_[i_] == '0' && i_ + 1 < n_ && s_[i_ + 1] >= '0' && s_[i_ + 1] <= '9') return DecodeError::Syntax;
        std::uint64_t v = 0;
        bool overflow = false;
        while (i_ < n_ && s_[i_] >= '0' && s_[i_] <= '9') {
            unsigned d = static_cast<unsigned>(s_[i_++] - '0');
            if (v > (UINT64_MAX - d) / 10) overflow = true; else v = v * 10 + d;
        }
        if (i_ < n_ && (s_[i_] == '.' || s_[i_] == 'e' || s_[i_] == 'E')) return DecodeError::IntegerRequired;
        (void)start;
        if (negative || overflow || v > kMaxCounter) return DecodeError::OutOfRange;
        t.number = v;
        return DecodeError::None;
    }

    const char* s_;
    std::size_t n_;
    std::size_t i_{0};
};

bool copy_id(const Token& t, char* dst) {
    if (!t.is_string || t.too_long || !valid_id(t.text, kMaxIdLength)) return false;
    std::memcpy(dst, t.text, std::strlen(t.text) + 1);
    return true;
}

}  // namespace

const char* to_string(DecodeError e) {
    switch (e) {
        case DecodeError::None: return "none";
        case DecodeError::Oversize: return "oversize_line";
        case DecodeError::Syntax: return "invalid_json";
        case DecodeError::DuplicateKey: return "duplicate_key";
        case DecodeError::UnknownKey: return "unknown_key";
        case DecodeError::MissingKey: return "missing_key";
        case DecodeError::WrongType: return "wrong_type";
        case DecodeError::IntegerRequired: return "integer_required";
        case DecodeError::OutOfRange: return "out_of_range";
        case DecodeError::BadIdentifier: return "bad_identifier";
        case DecodeError::BadVersion: return "bad_version";
        case DecodeError::BadType: return "bad_type";
        case DecodeError::BadAction: return "bad_action";
    }
    return "invalid_json";
}

DecodeError decode_command(const char* line, std::size_t length, Command& out) {
    if (length > kMaxLineBytes) return DecodeError::Oversize;
    Command c;
    std::uint16_t seen = 0;
    char type_text[16] = {};
    char action_text[16] = {};
    std::uint64_t speed = 0, ttl = 0, version = 0;

    Parser p(line, length);
    if (!p.eat('{')) return DecodeError::Syntax;
    bool first = true;
    while (!p.eat('}')) {
        if (!first && !p.eat(',')) return DecodeError::Syntax;
        first = false;
        char key[24];
        bool key_long = false;
        DecodeError e = p.string(key, sizeof key, key_long);
        if (e != DecodeError::None) return e == DecodeError::BadIdentifier ? DecodeError::Syntax : e;
        if (!p.eat(':')) return DecodeError::Syntax;
        Token t;
        e = p.value(t);
        if (e != DecodeError::None) return e;

        struct Spec { const char* name; Field bit; };
        static const Spec specs[] = {
            {"v", F_V}, {"type", F_TYPE}, {"boot_id", F_BOOT}, {"session_id", F_SESSION},
            {"command_id", F_COMMAND}, {"seq", F_SEQ}, {"observed_seq", F_OBSERVED},
            {"action", F_ACTION}, {"speed_pct", F_SPEED}, {"ttl_ms", F_TTL},
        };
        Field bit = static_cast<Field>(0);
        if (!key_long)
            for (const Spec& s : specs) if (std::strcmp(key, s.name) == 0) bit = s.bit;
        if (bit == 0) return DecodeError::UnknownKey;
        if (seen & bit) return DecodeError::DuplicateKey;
        seen |= bit;

        bool want_string = bit == F_TYPE || bit == F_BOOT || bit == F_SESSION || bit == F_COMMAND || bit == F_ACTION;
        if (t.is_string != want_string) return DecodeError::WrongType;
        switch (bit) {
            case F_V: version = t.number; break;
            case F_TYPE: if (t.too_long) return DecodeError::BadType; std::strncpy(type_text, t.text, sizeof type_text - 1); break;
            case F_ACTION: if (t.too_long) return DecodeError::BadAction; std::strncpy(action_text, t.text, sizeof action_text - 1); break;
            case F_BOOT: if (!copy_id(t, c.boot_id)) return DecodeError::BadIdentifier; break;
            case F_SESSION: if (!copy_id(t, c.session_id)) return DecodeError::BadIdentifier; break;
            case F_COMMAND: if (!copy_id(t, c.command_id)) return DecodeError::BadIdentifier; break;
            case F_SEQ: c.seq = t.number; break;
            case F_OBSERVED: c.observed_seq = t.number; break;
            case F_SPEED: speed = t.number; break;
            case F_TTL: ttl = t.number; break;
        }
    }
    if (!p.at_end()) return DecodeError::Syntax;

    if (!(seen & F_V) || !(seen & F_TYPE)) return DecodeError::MissingKey;
    if (version != 1) return DecodeError::BadVersion;

    std::uint16_t required, allowed;
    if (std::strcmp(type_text, "stop") == 0) {
        c.type = CommandType::Stop;
        required = allowed = F_V | F_TYPE | F_COMMAND;
    } else if (std::strcmp(type_text, "arm") == 0) {
        c.type = CommandType::Arm;
        required = allowed = F_V | F_TYPE | F_BOOT | F_SESSION | F_COMMAND | F_SEQ | F_OBSERVED;
    } else if (std::strcmp(type_text, "drive") == 0) {
        c.type = CommandType::Drive;
        required = allowed = F_V | F_TYPE | F_BOOT | F_SESSION | F_COMMAND | F_SEQ | F_OBSERVED |
                             F_ACTION | F_SPEED | F_TTL;
    } else {
        return DecodeError::BadType;
    }
    if (seen & ~allowed) return DecodeError::UnknownKey;
    if ((seen & required) != required) return DecodeError::MissingKey;

    if (c.type != CommandType::Stop) {
        if (c.seq < 1 || c.observed_seq < 1) return DecodeError::OutOfRange;
    }
    if (c.type == CommandType::Drive) {
        if (std::strcmp(action_text, "FORWARD") == 0) c.action = Action::Forward;
        else if (std::strcmp(action_text, "LEFT") == 0) c.action = Action::Left;
        else if (std::strcmp(action_text, "RIGHT") == 0) c.action = Action::Right;
        else if (std::strcmp(action_text, "REVERSE") == 0) c.action = Action::Reverse;
        else return DecodeError::BadAction;
        if (speed < 1 || speed > 100) return DecodeError::OutOfRange;
        if (ttl < 1 || ttl > kMaxTtlMs) return DecodeError::OutOfRange;
        c.speed_pct = static_cast<std::uint8_t>(speed);
        c.ttl_ms = static_cast<std::uint16_t>(ttl);
    }
    out = c;
    return DecodeError::None;
}

LineEvent LineReader::feed(std::uint8_t byte) {
    if (byte == '\n') {
        bool had_frame = !discard_;
        std::size_t n = size_;
        size_ = 0;
        discard_ = false;
        if (!had_frame) return LineEvent::None;
        if (n > 0 && buffer_[n - 1] == '\r') --n;
        buffer_[n] = '\0';
        length_ = n;
        return LineEvent::Line;
    }
    if (discard_) return LineEvent::None;
    if (size_ == kMaxLineBytes) {
        size_ = 0;
        discard_ = true;
        return LineEvent::Overflow;
    }
    buffer_[size_++] = static_cast<char>(byte);
    return LineEvent::None;
}

}  // namespace rover_v1
