"""Run after offline.py. All values are millimetres. No physical BLE or GPIO."""
from pathlib import Path
import sys,subprocess,os
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent))
from voice_bridge import Adapter
p=subprocess.Popen([str(root/('offline.exe' if os.name=='nt' else 'offline'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
def query(x):
 print(x,file=p.stdin,flush=True)
 return p.stdout.readline().split()
def reset():
 global i,client
 i=0;client=Adapter()
reset()
print('Enter LEFT RIGHT FLOOR SONAR. Optional fifth value sets fault mask. Type stop, loss, reset or quit.')
print('Example 800 2000 1106 820')
try:
 for line in sys.stdin:
  line=line.strip()
  if line=='quit':break
  if line=='reset':reset();continue
  if line=='stop':
   if i:print('Stop response',query('ack %d %s'%(i*128-1,client.reply(True).hex())))
   continue
  try:
   values=[800,2000,1106,800] if line=='loss' else list(map(int,line.split()))
   if len(values) not in (4,5) or any(not 0<=v<=5000 for v in values):raise ValueError
   l,r,f,s=values[:4];flags=values[4] if len(values)==5 else 0
  except ValueError:
   print('Expected four distances from 0 to 5000 and an optional fault mask');continue
  for j in range(6 if line=='loss' else 3):
   t=i*128
   raw,ns,reason=query('frame %d %d %d %d %d '%(i,t,flags|(256 if i else 0),f,s)+' '.join(map(str,[l,l,r,r]*4)))
   e=client.parse(bytes.fromhex(raw))
   if line!='loss':query('ack %d %s'%(t+1,client.reply().hex()))
   print('%6d ms  %-16s  PWM %+3d  %-18s %s'%(t,e.alert,e.pwm,reason,e.speech))
   i+=1
finally:p.stdin.close();p.wait()
