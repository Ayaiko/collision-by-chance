// Native C++17 test of the node wire codec against the shared golden fixtures.
// Usage: cpp_wire_test <repo-root>
// This proves the portable codec agrees with the Python validator on the same
// fixtures. It is NOT an Arduino/ESP32 cross-compile and touches no GPIO.
#include "../../firmware/rover_v1/include/wire.hpp"

#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

using namespace rover_v1;

static int failures = 0;
#define CHECK(cond) do { if (!(cond)) { ++failures; std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); } } while (0)

static std::vector<std::string> read_lines(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) { ++failures; std::printf("FAIL cannot open %s\n", path.c_str()); return {}; }
    std::vector<std::string> out;
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty() && line[0] != '#') out.push_back(line);
    }
    return out;
}

template <class T> static Sample<T> ok(Millis ms, T v) { Sample<T> s; s.valid = true; s.sample_ms = ms; s.value = v; s.fault = Fault::None; return s; }
template <class T> static Sample<T> bad(Millis ms, Fault f) { Sample<T> s; s.valid = false; s.sample_ms = ms; s.fault = f; return s; }

static Motion imu(bool angles) {
    Motion m;
    m.accel_ms2[0] = 0.12f; m.accel_ms2[1] = -0.05f; m.accel_ms2[2] = 9.81f;
    m.gyro_rad_s[0] = 0.0f; m.gyro_rad_s[1] = 0.01f; m.gyro_rad_s[2] = -0.002f;
    m.roll_deg = 0.7f; m.pitch_deg = -1.25f;
    m.roll_valid = m.pitch_valid = angles;
    return m;
}

static std::string enc_hello(const Hello& h) { char b[kMaxLineBytes + 2]; std::size_t n = encode_hello(h, b, sizeof b); return std::string(b, n); }
static std::string enc_tel(const Telemetry& t) { char b[kMaxLineBytes + 2]; std::size_t n = encode_telemetry(t, b, sizeof b); return std::string(b, n); }
static std::string enc_status(const Status& s) { char b[kMaxLineBytes + 2]; std::size_t n = encode_status(s, b, sizeof b); return std::string(b, n); }

static void test_encode_matches_golden(const std::string& root) {
    auto golden = read_lines(root + "/shared/rover_v1/fixtures/valid/node.ndjson");
    CHECK(golden.size() == 7);
    if (golden.size() != 7) return;
    std::vector<std::string> got;
    got.push_back(enc_hello({"rover01", "boot-a1", 1, 12}));

    Telemetry t1{"rover01", "boot-a1", 2, 1000, true, {}};
    t1.snapshot.distance = ok<std::uint16_t>(995, 800);
    t1.snapshot.motion = ok<Motion>(996, imu(true));
    t1.snapshot.light = ok<std::uint16_t>(990, 1400);
    t1.snapshot.obstacle = ok<bool>(998, false);
    got.push_back(enc_tel(t1));

    Telemetry t2{"rover01", "boot-a1", 3, 1100, false, {}};
    t2.snapshot.distance = bad<std::uint16_t>(1080, Fault::Timeout);
    t2.snapshot.motion = ok<Motion>(1090, imu(false));
    t2.snapshot.light = ok<std::uint16_t>(1095, 4095);
    t2.snapshot.obstacle = ok<bool>(1099, true);
    got.push_back(enc_tel(t2));

    Telemetry t3{"rover01", "boot-a1", 4, 1200, false, {}};
    t3.snapshot.distance = ok<std::uint16_t>(1190, 0);
    t3.snapshot.motion = bad<Motion>(1150, Fault::Disconnected);
    t3.snapshot.light = bad<std::uint16_t>(1100, Fault::NotCalibrated);
    t3.snapshot.obstacle = bad<bool>(1200, Fault::Invalid);
    got.push_back(enc_tel(t3));

    got.push_back(enc_status({"rover01", "boot-a1", 5, 1210, "c1", "s1", true, Action::Stop, false, "armed_no_motion"}));
    got.push_back(enc_status({"rover01", "boot-a1", 6, 1220, "c2", "s1", true, Action::Forward, true, "accepted"}));
    got.push_back(enc_status({"rover01", "boot-a1", 7, 1230, nullptr, nullptr, false, Action::Stop, false, "malformed"}));

    for (std::size_t i = 0; i < golden.size(); ++i) {
        std::string want = golden[i] + "\n";
        if (got[i] != want) {
            ++failures;
            std::printf("FAIL golden node line %zu\n  want %s  got  %s\n", i + 1, want.c_str(), got[i].c_str());
        }
    }
}

static void test_encode_rejects_invalid() {
    Telemetry t{"rover01", "boot-a1", 2, 1000, true, {}};
    t.snapshot.distance = ok<std::uint16_t>(1001, 800);  // sample from the future
    t.snapshot.motion = ok<Motion>(900, imu(true));
    t.snapshot.light = ok<std::uint16_t>(900, 1);
    t.snapshot.obstacle = ok<bool>(900, false);
    CHECK(enc_tel(t).empty());
    t.snapshot.distance = ok<std::uint16_t>(900, 4001);  // out of range
    CHECK(enc_tel(t).empty());
    t.snapshot.distance = ok<std::uint16_t>(900, 800);
    t.snapshot.light = ok<std::uint16_t>(900, 4096);
    CHECK(enc_tel(t).empty());
    t.snapshot.light = ok<std::uint16_t>(900, 1);
    Motion m = imu(true); m.accel_ms2[0] = NAN;
    t.snapshot.motion = ok<Motion>(900, m);
    CHECK(enc_tel(t).empty());
    t.snapshot.motion = ok<Motion>(900, imu(true));
    Sample<bool> contradictory = ok<bool>(900, false); contradictory.fault = Fault::Timeout;
    t.snapshot.obstacle = contradictory;
    CHECK(enc_tel(t).empty());
    Sample<bool> no_reason = bad<bool>(900, Fault::None);
    t.snapshot.obstacle = no_reason;
    CHECK(enc_tel(t).empty());
    t.snapshot.obstacle = ok<bool>(900, false);
    CHECK(!enc_tel(t).empty());

    CHECK(enc_hello({"rover 01", "boot-a1", 1, 1}).empty());  // id pattern
    CHECK(enc_hello({"rover01", "boot-a1", 0, 1}).empty());   // seq >= 1
    CHECK(enc_hello({"rover01", "boot-a1", 9007199254740992ULL, 1}).empty());
    CHECK(enc_status({"rover01", "boot-a1", 5, 1, "c1", "s1", true, Action::Stop, true, "x"}).empty());
    CHECK(enc_status({"rover01", "boot-a1", 5, 1, "c1", "s1", true, Action::Forward, false, "x"}).empty());
    CHECK(enc_status({"rover01", "boot-a1", 5, 1, "c1", nullptr, true, Action::Forward, true, "x"}).empty());
    CHECK(enc_status({"rover01", "boot-a1", 5, 1, "c1", "s1", true, Action::Stop, false, ""}).empty());

    char tiny[16];
    CHECK(encode_hello({"rover01", "boot-a1", 1, 12}, tiny, sizeof tiny) == 0);  // never truncates
}

static void test_decode_golden_commands(const std::string& root) {
    auto valid = read_lines(root + "/shared/rover_v1/fixtures/valid/commands.ndjson");
    CHECK(valid.size() == 4);
    for (const auto& line : valid) {
        Command c;
        DecodeError e = decode_command(line.data(), line.size(), c);
        if (e != DecodeError::None) { ++failures; std::printf("FAIL valid command rejected (%s): %s\n", to_string(e), line.c_str()); }
    }
    if (valid.size() == 4) {
        Command c;
        CHECK(decode_command(valid[1].data(), valid[1].size(), c) == DecodeError::None);
        CHECK(c.type == CommandType::Drive);
        CHECK(std::strcmp(c.boot_id, "boot-a1") == 0 && std::strcmp(c.session_id, "s1") == 0);
        CHECK(std::strcmp(c.command_id, "c2") == 0);
        CHECK(c.seq == 2 && c.observed_seq == 3 && c.action == Action::Forward);
        CHECK(c.speed_pct == 20 && c.ttl_ms == 300);
        CHECK(decode_command(valid[3].data(), valid[3].size(), c) == DecodeError::None);
        CHECK(c.type == CommandType::Stop && std::strcmp(c.command_id, "stop1") == 0);
        CHECK(decode_command(valid[0].data(), valid[0].size(), c) == DecodeError::None);
        CHECK(c.type == CommandType::Arm && c.observed_seq == 2);
    }
    auto invalid = read_lines(root + "/shared/rover_v1/fixtures/invalid/commands.ndjson");
    CHECK(invalid.size() >= 20);
    for (const auto& line : invalid) {
        Command c;
        if (decode_command(line.data(), line.size(), c) == DecodeError::None) {
            ++failures; std::printf("FAIL invalid command accepted: %s\n", line.c_str());
        }
    }
}

static void test_line_reader() {
    LineReader r;
    const char* wire = "{\"a\":1}\r\n{\"b\":2}\n";
    std::vector<std::string> lines;
    for (const char* p = wire; *p; ++p) {
        LineEvent ev = r.feed(static_cast<std::uint8_t>(*p));
        if (ev == LineEvent::Line) lines.emplace_back(r.line(), r.length());
    }
    CHECK(lines.size() == 2);
    if (lines.size() == 2) { CHECK(lines[0] == "{\"a\":1}"); CHECK(lines[1] == "{\"b\":2}"); }

    LineReader big;
    int overflows = 0, got = 0;
    for (std::size_t i = 0; i < kMaxLineBytes + 100; ++i)
        if (big.feed('x') == LineEvent::Overflow) ++overflows;
    if (big.feed('\n') == LineEvent::Line) ++got;   // tail of oversize frame discarded
    for (const char* p = "{}\n"; *p; ++p)
        if (big.feed(static_cast<std::uint8_t>(*p)) == LineEvent::Line) { ++got; CHECK(std::string(big.line(), big.length()) == "{}"); }
    CHECK(overflows == 1);
    CHECK(got == 1);

    LineReader exact;  // exactly kMaxLineBytes before LF is allowed
    std::size_t n = 0;
    for (std::size_t i = 0; i < kMaxLineBytes; ++i) CHECK(exact.feed('y') == LineEvent::None);
    if (exact.feed('\n') == LineEvent::Line) n = exact.length();
    CHECK(n == kMaxLineBytes);

    LineReader reset;
    for (const char* p = "{\"partial"; *p; ++p) reset.feed(static_cast<std::uint8_t>(*p));
    reset.clear();  // link reset: stale partial frame must not merge with the next
    for (const char* p = "{}\n"; *p; ++p)
        if (reset.feed(static_cast<std::uint8_t>(*p)) == LineEvent::Line) CHECK(std::string(reset.line(), reset.length()) == "{}");
}

int main(int argc, char** argv) {
    std::string root = argc > 1 ? argv[1] : ".";
    test_encode_matches_golden(root);
    test_encode_rejects_invalid();
    test_decode_golden_commands(root);
    test_line_reader();
    if (failures) { std::printf("cpp_wire_test: %d failure(s)\n", failures); return 1; }
    std::printf("cpp_wire_test: PASS\n");
    return 0;
}
