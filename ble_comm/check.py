"""Local build and regression runner. No board or cloud connection."""
from pathlib import Path
import sys,subprocess,shutil,os
root=Path(__file__).resolve().parent.parent
os.chdir(root)
if not __debug__:raise RuntimeError('Disable Python optimization before testing')
node=shutil.which('node')
if not node:
 n=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
 if n.exists():node=str(n)
def run(*cmd):
 print('Running',' '.join(cmd),flush=True)
 rc=subprocess.run(cmd).returncode
 if rc:sys.exit(rc)
run(sys.executable,'ble_comm/tests/offline.py')
if not node:raise RuntimeError('Node required for the voice tests')
run(node,'--test','voice_agent/test_handsfree.cjs','voice_agent/test_connected.cjs')
if '--webots' in sys.argv:run(sys.executable,'ble_comm/tests/run.py')
print('All selected checks passed')
