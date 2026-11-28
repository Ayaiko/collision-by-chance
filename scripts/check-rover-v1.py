#!/usr/bin/env python3
"""Run fresh independent test suites so legacy module names do not collide.

Python suites are mandatory (a missing suite is a failure, not a pass).
Native C++ contract tests run when a C++17 compiler is available (CXX, c++ or g++);
otherwise they are reported as SKIPPED, which is not a pass. On macOS hosts whose
default SDK is newer than the linker, set SDKROOT to a compatible SDK.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITES = ('tests/contracts', 'gateway/sim', 'gateway/gesture', 'gateway/voice')
CPP_TESTS = (
    ('cpp_ports_smoke', ['tests/contracts/cpp_ports_smoke.cpp'], []),
    ('cpp_wire_test', ['tests/contracts/cpp_wire_test.cpp', 'firmware/rover_v1/src/wire.cpp'], [str(ROOT)]),
    ('cpp_safety_test', ['tests/contracts/cpp_safety_test.cpp', 'firmware/rover_v1/src/safety.cpp',
                         'firmware/rover_v1/src/wire.cpp'], []),
)
CXXFLAGS = ['-std=c++17', '-Wall', '-Wextra', '-Werror']


def run_cpp():
    cxx = os.environ.get('CXX') or shutil.which('c++') or shutil.which('g++')
    if not cxx:
        print('SKIPPED (not a pass): native C++ tests — no C++ compiler found', flush=True)
        return False
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for name, sources, args in CPP_TESTS:
            exe = str(Path(tmp) / name)
            build = [cxx, *CXXFLAGS, *sources, '-o', exe]
            print('RUN:', ' '.join(build), flush=True)
            rc = subprocess.run(build, cwd=ROOT).returncode
            if rc == 0:
                print('RUN:', name, *args, flush=True)
                rc = subprocess.run([exe, *args], cwd=ROOT).returncode
            print(f'EXIT {rc}: {name}', flush=True)
            failed |= rc != 0
    return failed


if __name__ == '__main__':
    failed = False
    for suite in SUITES:
        if not (ROOT / suite).is_dir():
            print('MISSING (not a pass):', suite, flush=True)
            failed = True
            continue
        cmd = [sys.executable, '-m', 'unittest', 'discover', '-s', suite, '-v']
        print('RUN:', ' '.join(cmd), flush=True)
        rc = subprocess.run(cmd, cwd=ROOT).returncode
        print(f'EXIT {rc}: {suite}', flush=True)
        failed |= rc != 0
    failed |= run_cpp()
    sys.exit(int(failed))
