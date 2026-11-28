#!/usr/bin/env python3
"""Preview or install selected upstream skills at a reviewed pinned revision.
Run in a repo clone with Git, npm and Node >=22.20.0. No global installs.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

REV = '22f0b463e7a5e579904dd6211a520321035526f7'
SOURCE = 'obra/superpowers@' + REV
SKILLS = ('using-superpowers', 'brainstorming', 'writing-plans', 'executing-plans',
          'test-driven-development', 'systematic-debugging', 'requesting-code-review',
          'receiving-code-review', 'verification-before-completion',
          'using-git-worktrees', 'subagent-driven-development', 'finishing-a-development-branch')
ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true', help='Actually download and install after reviewing the pinned source')
    args = parser.parse_args()
    npx = shutil.which('npx') or shutil.which('npx.cmd') or 'npx'
    cmd = [npx,'--yes','skills@1.9.1','add',SOURCE,'--skill',*SKILLS,'--agent','claude-code','codex','--copy','--yes']
    print('Source:', 'https://github.com/obra/superpowers/tree/'+REV)
    print('Project:', ROOT)
    print('Command:', subprocess.list2cmdline(cmd))
    if not args.install:
        print('Preview only. Review the source, then rerun with --install.')
        return 0
    if not (ROOT/'.git').exists():
        raise SystemExit('Run from a real repo clone after copying the kit, not a standalone extracted kit.')
    node = shutil.which('node')
    if not node:
        raise SystemExit('Install Node.js >=22.20.0 first.')
    version = subprocess.check_output([node,'--version'],text=True).strip().lstrip('v')
    if tuple(map(int, version.split('.'))) < (22,20,0):
        raise SystemExit('Node.js >=22.20.0 required by pinned skills CLI; installed '+version)
    # Do not use shell=True; arguments are a fixed allowlist. On Windows use
    # node + npx-cli.js if the shim is a cmd file to avoid shell interpretation.
    if sys.platform=='win32' and npx.lower().endswith('.cmd'):
        npx_js = Path(npx).parent/'node_modules/npm/bin/npx-cli.js'
        if not npx_js.is_file():
            raise SystemExit('Cannot locate npm npx-cli.js. Run the printed command manually in PowerShell.')
        cmd = [node,str(npx_js),*cmd[1:]]
    subprocess.run(cmd,cwd=ROOT,check=True)
    subprocess.run([*cmd[:cmd.index('add')], 'list'],cwd=ROOT,check=True)
    print('Review installed files and generated skills-lock.json before committing. Do not commit secrets.')
    return 0

if __name__ == '__main__': raise SystemExit(main())
