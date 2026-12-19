from pathlib import Path
import os,sys,subprocess,shutil,csv
root=Path(__file__).resolve().parent
os.chdir(root)
wb=os.getenv('WEBOTS_EXE') or shutil.which('webots') or r'C:\Program Files\Webots\msys64\ucrt64\bin\webots.exe'
b=Path(wb).parent
os.environ['PATH']=os.pathsep.join([str(b/'cpp'),str(b),str(Path(sys.executable).parent),os.environ['PATH']])
subprocess.run(['g++','-std=c++17','-O2','-static','host.cpp','-o','host.exe'],check=True)
os.environ['SARATHI_RUN']=str(os.getpid())
subprocess.run([wb,'--batch','--minimize','--mode=fast','--no-rendering','--stdout','--stderr',str(root/'worlds/Drive.wbt')],timeout=120,check=True)
assert (root/'done.txt').read_text()==os.environ['SARATHI_RUN']
assert all(row['pass']=='True' for row in csv.DictReader(open('summary.csv')))
