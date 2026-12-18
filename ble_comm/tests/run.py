from pathlib import Path
import os,sys,subprocess,shutil,csv
root=Path(__file__).resolve().parent
os.chdir(root)
wb=os.getenv('WEBOTS_EXE') or shutil.which('webots') or r'C:\Program Files\Webots\msys64\ucrt64\bin\webots.exe'
b=Path(wb).parent
os.environ['PATH']=os.pathsep.join([str(b/'cpp'),str(b),str(Path(sys.executable).parent),os.environ['PATH']])
subprocess.run(['g++','-std=c++17','-O2','-static','host.cpp','-o','host.exe'],check=True)
import uuid
token=uuid.uuid4().hex
os.environ['SARATHI_RUN']=token
subprocess.run(['g++','-std=c++17','-O2','-static','../../steering_tests/check.cpp','-o','guard.exe'],check=True)
subprocess.run([str(root/'guard.exe')],check=True)
with open('webots.log','w') as log:
 subprocess.run([wb,'--batch','--minimize','--mode=fast','--no-rendering','--stdout','--stderr',str(root/'worlds/Drive.wbt')],timeout=300,check=True,stdout=log,stderr=subprocess.STDOUT)
rows=list(csv.DictReader(open('summary.csv')))
if (root/'done.txt').read_text()!=token+' '+str(len(rows)) or len(rows)!=56:
 raise RuntimeError("Missing, incomplete or stale Webots output")
subprocess.run([sys.executable,'report.py'],check=True)
failures=[r['scene'] for r in rows if r['pass']!='True']
if failures:sys.exit("Failed checks: "+", ".join(failures))
