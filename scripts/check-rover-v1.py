#!/usr/bin/env python3
"""Run fresh independent test suites so legacy module names do not collide."""
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
SUITES=('tests/contracts','gateway/sim','gateway/gesture','gateway/voice')
if __name__=='__main__':
    failed=False
    for suite in SUITES:
        if not (ROOT/suite).is_dir():
            print('MISSING (not a pass):',suite,flush=True)
            failed=True
            continue
        cmd=[sys.executable,'-m','unittest','discover','-s',suite,'-v']
        print('RUN:', ' '.join(cmd),flush=True)
        rc=subprocess.run(cmd,cwd=ROOT).returncode
        print(f'EXIT {rc}: {suite}',flush=True)
        failed|=rc!=0
    sys.exit(int(failed))
