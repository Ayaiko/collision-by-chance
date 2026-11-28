#pragma once
#include <cstddef>
#include <cstdint>

// Hardware-independent C++17 node interface proposal. No Arduino, GPIO or PWM
// dependencies; production adapters implement these only after pin validation.
namespace rover_v1 {
using Millis = std::uint64_t;  // monotonic, boot-relative, wrap-extended

enum class Fault : std::uint8_t { None, Timeout, OutOfRange, Disconnected, Invalid, NotCalibrated };

template<class T> struct Sample {
    bool valid{false};
    Millis sample_ms{0};
    T value{};                    // do not use if invalid; serialize as null
    Fault fault{Fault::Invalid};  // valid requires None
};
struct Motion {
    float accel_ms2[3]{};
    float gyro_rad_s[3]{};
    float roll_deg{0}, pitch_deg{0};
    bool roll_valid{false}, pitch_valid{false}; // unavailable angle -> JSON null
};
enum class Action : std::uint8_t { Stop, Forward, Left, Right, Reverse };
struct MotorState {
    Action applied{Action::Stop};
    bool enabled{false}; // applied logical state only, not measured speed
};

class Clock { public: virtual ~Clock() = default; virtual Millis now_ms() const = 0; };
class DistanceSensor { public: virtual ~DistanceSensor() = default; virtual Sample<std::uint16_t> read() = 0; }; // mm
class IMUSensor { public: virtual ~IMUSensor() = default; virtual Sample<Motion> read() = 0; };
class LightSensor { public: virtual ~LightSensor() = default; virtual Sample<std::uint16_t> read() = 0; }; // ADC 0..4095
class ObstacleSensor { public: virtual ~ObstacleSensor() = default; virtual Sample<bool> read() = 0; }; // true = blocked
class SerialTransport {
public:
    virtual ~SerialTransport() = default;
    virtual std::size_t read(std::uint8_t* dst, std::size_t capacity) = 0; // bounded nonblocking
    virtual std::size_t write(const std::uint8_t* src, std::size_t size) = 0; // partial writes possible
};
class MotorDriver {
public:
    virtual ~MotorDriver() = default;
    virtual void disable() = 0; // hardware default disabled, idempotent
    // Only node-local safety controller may call. Never called by serial parser or AI directly.
    virtual bool apply(Action action, std::uint8_t speed_pct) = 0;
    virtual MotorState state() const = 0;
};
struct Snapshot {
    Sample<std::uint16_t> distance;
    Sample<Motion> motion;
    Sample<std::uint16_t> light;
    Sample<bool> obstacle;
};
} // namespace rover_v1
