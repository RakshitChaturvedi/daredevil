from pathlib import Path
import os,sys,random,statistics as st,subprocess,time,struct,json,csv,shutil
root=Path(__file__).resolve().parent
os.chdir(root)
sys.path.insert(0,str(root.parent))
from voice_bridge import Adapter,pack,NAMES
assert __debug__, 'Run without -O'
if os.name=='nt':
 b=Path(os.environ.get('WEBOTS_EXE',r'C:\Program Files\Webots\msys64\ucrt64\bin\webots.exe')).parent
 os.environ['PATH']=os.pathsep.join([str(b/'cpp'),str(b),os.environ['PATH']])
exe=root/('offline.exe' if os.name=='nt' else 'offline')
subprocess.run(['g++','-std=c++17','-O2',*(['-static'] if os.name=='nt' else []),'host.cpp','-o',str(exe)],check=True)
rng=random.Random(711)
results={}
def pct(arr):
 a=sorted(arr)
 return {k:round(a[int((len(a)-1)*p)],3) for k,p in [('median',.5),('p95',.95),('p99',.99),('max',1)]}
proc=subprocess.Popen([str(exe)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
def ask(line):
 print(line,file=proc.stdin,flush=True)
 return proc.stdout.readline().split()
def frame(i,f=1106,s=800,l=800,r=2000,flags=0):
 line='frame %d %d %d %d %d '%(i,i*128,flags,f,s)+' '.join(map(str,[l,l,r,r]*4))
 b,n,reason=ask(line)
 return bytes.fromhex(b),int(n),reason
def ack(t,b):return list(map(int,ask('ack %d %s'%(t,b.hex()))))
def flips(b):
 for i in range(len(b)*8):
  a=bytearray(b);a[i//8]^=1<<(i%8);yield bytes(a)
a=Adapter()
raw=frame(0)[0]
a.parse(raw)
for x in list(flips(raw))+[raw[:i] for i in range(20)]+[raw+b'x',raw]:
 try:a.parse(x)
 except ValueError:continue
 raise AssertionError(x)
for x in list(flips(a.reply()))+[a.reply()[:i] for i in range(1,10)]+[a.reply()+b'x']:
 assert not ack(5,x)[0]
assert ack(10,pack(struct.pack('<BIHB',1,555,1,0)))==[0,0]
assert ack(20,a.reply())==[1,1]
assert ack(21,a.reply())==[0,1]
assert ack(521,a.reply())==[0,0]
assert ack(522,a.reply(True))==[2,0]
assert Adapter().parse(frame(1)[0]).alert=='stopped'
frame(0)
assert ack(181,a.reply())==[0,0]
for seq in [65534,65535,0,1]:
 if seq==65534:a=Adapter()
 a.parse(pack(raw[:5]+struct.pack('<H',seq)+raw[7:18]))
results['rejected_single_bit_errors']=240
# Synthetic repeatable end-to-end exchange. Includes pipe overhead, no RF.
a=Adapter();elapsed=[];compute=[]
for i in range(3000):
 start=time.perf_counter_ns()
 raw,ns,_=frame(i,flags=256 if i else 0)
 e=a.parse(raw)
 assert ack(i*128+1,a.reply())==[1,1] and e.missing==0
 if i:assert e.pwm>0
 elapsed.append((time.perf_counter_ns()-start)/1000)
 compute.append(ns/1000)
results['3000_local_roundtrip_us']=pct(elapsed)
results['cpp_fusion_encode_us']=pct(compute)
# Exhaust the specified finite Cartesian grid. Each case starts with two good moving frames.
import itertools
count=0
for f,s,l,r in itertools.product([0,956,957,1106,1255,1256,2001],[0,19,20,349,350,800,1050,1051,1400,1401,4000,4001],[0,349,350,800,1050,1051,1499,1500,2000],[0,800,1499,1500,2000]):
 frame(0);frame(1)
 e=Adapter().parse(frame(2,f,s,l,r)[0]);count+=1
 if e.pwm:
  assert abs(f-1106)<150 and 350<=s<=4000 and min(l,r)>=350 and abs(e.pwm)<=64
  assert (r if e.pwm>0 else l)>=1500 and abs(l-r)>=300
  assert not(s<=1050<min(l,r))
  assert min(s,l,r)>1050 or abs(min(l,r)-s)<=600
results['boundary_cases']=count
for flag in [1,2,4,8,16,32,64,128,256,512,1024]:
 frame(0);frame(1);assert not Adapter().parse(frame(2,flags=flag)[0]).pwm
results['fault_cases']=11
# Separate truth from noisy measurements. Classify proximity by either forward instrument.
for sigma in [0,25,75,150]:
 tp=fn=fp=tn=0
 for i in range(2000):
  truth=rng.randint(500,1600)
  dist=lambda:round(rng.gauss(truth,sigma))
  e=Adapter().parse(frame(0,s=dist(),l=dist())[0])
  warn=e.alert in ('obstacle','sonar_only','disagreement')
  if truth<=1050:
   if warn:tp+=1
   else:fn+=1
  elif warn:fp+=1
  else:tn+=1
 results['synthetic_sigma_%d_mm'%sigma]=dict(tp=tp,fn=fn,fp=fp,tn=tn,accuracy=(tp+tn)/2000,recall=tp/(tp+fn),precision=tp/(tp+fp))
# Explicit artificial loss with jitter and expired acknowledgements.
for loss in [0,.01,.05,.2,.5]:
 a=Adapter();received=accepted=gaps=0;last=0;expired=0
 for i in range(1000):
  b=frame(i)[0]
  if rng.random()>=loss:
   e=a.parse(b);received+=1;gaps+=e.missing
   if rng.random()>=loss:
    delay=rng.randint(5,65)
    assert ack(i*128+delay,a.reply())[0]==1
    last=i*128+delay;accepted+=1
  expired+=i*128-last>500
 results['model_loss_per_direction_'+str(loss)]=dict(received=received,sequence_gaps=gaps,accepted=accepted,expired_sample_count=expired)
# Delay sweep includes in-order, delayed, dropped and superseded responses.
for lag in [0,32,64,127,128,160,180,181,500]:
 a=Adapter()
 for i in range(2):
  raw=frame(i)[0]
  e=a.parse(raw)
  reply=a.reply()
  if lag>=128:frame(i+1)
  assert ack(i*128+lag,reply)[0]==int(lag<128)
# A stale heartbeat blocks motion through the real supervisor and remains latched.
a=Adapter()
a.parse(frame(0)[0]);assert ack(1,a.reply())[0]==1
for i in range(1,6):
 event=a.parse(frame(i,flags=256)[0])
 assert (event.pwm!=0)==(i<4)
 if i==4:assert ack(513,a.reply())[0]==1
results['loss_shutdown_at_ms']=512
results['delay_sweep_ms']=[0,32,64,127,128,160,180,181,500]

proc.stdin.close();assert proc.wait()==0
Path('metrics.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results))

