#pragma once
// Portable C++17 codec for the USB Serial v1 contract (shared/rover_v1/serial.schema.json).
// No Arduino, heap, exceptions or GPIO. The node ENCODES hello/telemetry/status and
// DECODES arm/drive/stop. Golden fixtures in shared/rover_v1/fixtures are the
// cross-language agreement with gateway/rover_v1/serial_contract.py.
//
// Deliberately stricter than the Python validator on input: JSON string escapes
// and non-ASCII bytes are rejected (all identifiers are [A-Za-z0-9_.:-]).
#include <cstddef>
#include <cstdint>

#include "ports.hpp"

namespace rover_v1 {

constexpr std::size_t kMaxLineBytes = 2048;  // excludes LF, includes optional CR
constexpr std::size_t kMaxIdLength = 64;
constexpr std::uint64_t kMaxCounter = 9007199254740991ULL;  // 2^53 - 1
constexpr std::uint16_t kMaxDistanceMm = 4000;
constexpr std::uint16_t kMaxLightRaw = 4095;
constexpr std::uint16_t kMaxTtlMs = 300;

struct Hello {
    const char* device_id;
    const char* boot_id;
    std::uint64_t seq;
    std::uint64_t uptime_ms;
};

struct Telemetry {
    const char* device_id;
    const char* boot_id;
    std::uint64_t seq;
    std::uint64_t uptime_ms;
    bool simulated;
    Snapshot snapshot;
};

struct Status {
    const char* device_id;
    const char* boot_id;
    std::uint64_t seq;
    std::uint64_t uptime_ms;
    const char* command_id;  // nullptr -> JSON null
    const char* session_id;  // nullptr -> JSON null
    bool accepted;
    Action actual_action;
    bool motor_enabled;
    const char* reason;
};

// Encoders write one canonical line including the trailing LF and return its
// length, or 0 if the message violates the contract or does not fit. Output is
// never truncated.
std::size_t encode_hello(const Hello& m, char* out, std::size_t capacity);
std::size_t encode_telemetry(const Telemetry& m, char* out, std::size_t capacity);
std::size_t encode_status(const Status& m, char* out, std::size_t capacity);

const char* fault_reason(Fault f);  // nullptr for Fault::None
const char* action_name(Action a);

enum class CommandType : std::uint8_t { Arm, Drive, Stop };

struct Command {
    CommandType type{CommandType::Stop};
    char boot_id[kMaxIdLength + 1]{};
    char session_id[kMaxIdLength + 1]{};
    char command_id[kMaxIdLength + 1]{};
    std::uint64_t seq{0};
    std::uint64_t observed_seq{0};
    Action action{Action::Stop};
    std::uint8_t speed_pct{0};
    std::uint16_t ttl_ms{0};
};

enum class DecodeError : std::uint8_t {
    None,
    Oversize,
    Syntax,
    DuplicateKey,
    UnknownKey,
    MissingKey,
    WrongType,
    IntegerRequired,
    OutOfRange,
    BadIdentifier,
    BadVersion,
    BadType,
    BadAction,
};
const char* to_string(DecodeError e);

// Decode one line (without LF; a single trailing CR is tolerated).
// On any error `out` must not be used; callers treat errors as fail-closed.
DecodeError decode_command(const char* line, std::size_t length, Command& out);

enum class LineEvent : std::uint8_t { None, Line, Overflow };

// Bounded byte-at-a-time framer. After Overflow the rest of that frame is
// discarded up to the next LF. Call clear() on link reset.
class LineReader {
public:
    LineEvent feed(std::uint8_t byte);
    const char* line() const { return buffer_; }
    std::size_t length() const { return length_; }
    void clear() { size_ = 0; length_ = 0; discard_ = false; }

private:
    char buffer_[kMaxLineBytes + 1]{};
    std::size_t size_{0};
    std::size_t length_{0};
    bool discard_{false};
};

}  // namespace rover_v1
