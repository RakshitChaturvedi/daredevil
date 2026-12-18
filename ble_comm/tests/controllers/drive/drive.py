"""Webots supervisor for Sarathi. All distances in mm unless explicitly noted."""
from controller import Supervisor
from pathlib import Path
import csv,sys,os,traceback,subprocess,random
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root.parent))
from voice_bridge import Adapter
robot=Supervisor()
faults=dict(stop=1,stall=2,disconnect=4,stale=8,partial=16,freeze=32,
            sonar_stale=64,sonar_repeat=128,floor_stale=512,skew=1024,
            disarm=2048,pose_lost=4096,floor_repeat=8192,grid_repeat=16384)
static='sonar_only unconfirmed clear left_gap right_gap blocked center reverse jitter drop rise occlusion close'.split()
extra='stop_pulse heartbeat_loss corrupt_ack voice_stop one_loss partial_recover sonar_timeout sonar_recover floor_zero grid_zero range_over combined safe_return noise'.split()
moving={f'{kind}_{speed}':(kind,speed) for kind in ('drop10','drop20','step12','wall','flat') for speed in (400,750,1200)}
cases=static+list(faults)+extra+list(moving)
def run():
 def sensor(name):
    s=robot.getDevice(name);s.enable(16);return s
 grid=[sensor('f%d%d'%divmod(i,8)) for i in range(64)]
 sonar=sensor('sonar');floor=sensor('down');enc=sensor('encoder')
 motor=robot.getDevice('lateral');motor.setPosition(float('inf'));motor.setVelocity(0)
 def pos(key,*xyz):robot.getFromDef(key).getField('translation').setSFVec3f(list(xyz))
 rng=random.Random(93)
 with subprocess.Popen([str(root/'host.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc,open(root/'frames.csv','w',newline='') as f,open(root/'summary.csv','w',newline='') as s:
    def ask(*args):
      print(*args,file=proc.stdin,flush=True)
      line=proc.stdout.readline()
      if not line:raise RuntimeError('host.exe ended during '+scene)
      return line.split()
    w=csv.writer(f);summary=csv.writer(s)
    w.writerow('scene frame time floor sonar alert left right request reason pwm expired encoder axle_mm ack cpu_ns'.split()+['g'+str(i) for i in range(16)])
    summary.writerow('scene min_pwm max_pwm final_reason pass frames first_warning_mm finding'.split())
    for scene in cases:
      motor.setVelocity(0);adapter=Adapter()
      kind,speed=moving.get(scene,('',0))
      size=int(1460/(speed*.128))+1 if speed else 22
      h=[];angles=[];labels=[];reasons=[];errors=[];first=None;notes=[]
      def check(ok,msg):
        if not ok and msg not in errors:errors.append(msg)
      for k in range(size):
        fault=k>=11
        dist=1500-round(k*.128*speed) if speed else 740
        edge=0 if speed else -.4
        pos('CANE',-dist/1000,0,0)
        pos('DECK',edge-1.5,0,-.1)
        offset={'drop10':-.10,'drop20':-.20,'step12':.12}.get(kind,0) if speed else (-.2 if scene in ('drop','combined') else .12 if scene=='rise' else 0)*fault
        pos('LANDING',edge+1.5,0,-.1+offset)
        pos('BOX',.1,0 if scene=='blocked' or kind=='wall' else 5,.45)
        empty=bool(speed) or scene in ('clear','blocked','sonar_only') or (scene=='safe_return' and fault)
        y=5 if empty else -.19 if scene=='left_gap' or scene=='reverse' and fault else 0 if scene=='center' else .005*(-1)**k if scene=='jitter' else .19
        pos('T5',-.53 if scene=='close' else .1,y,.7 if scene=='occlusion' and fault else 1.04)
        pos('T1',-.13,6 if speed or scene in ('clear','unconfirmed','close') or scene=='safe_return' and fault else 0,.18)
        for _ in range(8):
          if robot.step(16)<0:raise SystemExit
        t=round(robot.getTime()*1000)
        down=round(floor.getValue()*1000);us=round(sonar.getValue()*1000)
        a=[round(x.getValue()*1000) for x in grid]
        g=[min(a[16*i+2*j+q] for q in (0,1,8,9)) for i in range(4) for j in range(4)]
        flags=faults.get(scene,0)*fault
        if scene=='stop_pulse' and k==11:flags=1
        if scene=='partial_recover' and k==11:flags=16
        if scene=='sonar_timeout' and fault or scene=='sonar_recover' and k==11:us=0
        if scene=='floor_zero' and fault:down=0
        if scene=='grid_zero' and fault:g[0]=0
        if scene=='range_over' and fault:us=4001
        if scene=='combined' and fault:us=0
        if scene=='noise':
          g=[v+rng.randint(-25,25) for v in g];us+=rng.randint(-25,25);down+=rng.randint(-25,25)
        if k and scene!='disconnect':flags|=256
        raw,ns,reason,req,expired=ask("sim",k,t,flags,down,us,*g)
        e=adapter.parse(bytes.fromhex(raw));pwm=e.pwm
        check(e.missing==0 and not int(expired) and abs(pwm)<=64,'packet, expiration or PWM bound')
        check(not pwm or (e.left_mm if pwm<0 else e.right_mm)>=1500,'steering into obstruction')
        if h:check(h[-1]*pwm>=0 and abs(pwm)<=abs(h[-1])+12,'slew or reversal')
        if first is None and e.alert not in ('clear','caution','unknown'):first=dist
        ack='lost'
        if not (scene=='heartbeat_loss' and fault or scene=='one_loss' and k==11):
          stop=scene=='voice_stop' and k==10
          reply=bytearray(adapter.reply(stop))
          if scene=='corrupt_ack' and fault:reply[-1]^=1
          ack=ask('ack',t+8+(300 if flags&32 else 0),reply.hex())[0]
          check(ack==('2' if stop else '0' if scene=='voice_stop' and fault or scene=='corrupt_ack' and fault else '1'),'ack policy')
        motor.setVelocity(pwm/255*6.28)
        h.append(pwm);labels.append(e.alert);angles.append(enc.getValue());reasons.append(reason)
        w.writerow([scene,k,t,down,us,e.alert,e.left_mm,e.right_mm,req,reason,pwm,expired,angles[-1],dist,ack,ns,*g])
      if speed:
        check(not any(h),'unexpected lateral drive on approach')
        if kind=='flat':check(first is None and labels[-1]=='clear','flat false alert')
        else:
          check(first is not None and first>=600,'warning later than 600 mm')
          expected='possible_drop' if kind.startswith('drop') else 'possible_step' if kind=='step12' else 'obstacle'
          check(expected in labels,'missing '+expected)
          if kind=='wall':
            check('possible_step' not in labels and labels[-1]=='obstacle','wall confused with step')
          if kind=='step12':check('obstacle' not in labels and labels[-1]=='possible_step','step confused with wall')
      elif scene in ('sonar_only','unconfirmed','clear','blocked','center','jitter','close'):
        check(not any(h),'unexpected drive')
        target={'sonar_only':'sonar_only','unconfirmed':'disagreement','clear':'clear'}.get(scene,'obstacle')
        check(labels[-1]==target,'expected '+target+' got '+labels[-1])
      elif scene in ('left_gap','right_gap','noise','one_loss'):
        sign=-1 if scene=='left_gap' else 1
        check(all(x*sign>0 for x in h[2:]) and (angles[-1]-angles[1])*sign>0,'direction or encoder')
      else:
        check(h[10]>0,'missing precondition')
        if scene=='reverse':check(h[11]==0 and max(h[12:])<0,'reversal')
        elif scene in ('heartbeat_loss','corrupt_ack'):check(h[13]>0 and not any(h[14:]),'heartbeat cutoff')
        elif scene in ('partial_recover','sonar_recover'):check(h[11]==0 and h[-1]>0,'recovery')
        else:check(not any(h[11:]),'failed to inhibit')
        if scene in ('drop','rise','combined'):check(labels[11]==('possible_step' if scene=='rise' else 'possible_drop'),'ground priority')
        if scene=='occlusion':check(all(x=='obstacle' for x in labels[11:]),'occluded beam mistaken for step')
        if scene in ('voice_stop','stop_pulse','stop','stall','disconnect','freeze'):check(labels[-1]=='stopped','latch')
      summary.writerow([scene,min(h),max(h),reason,not errors,len(h),first if speed else '',', '.join(errors+notes)])
      s.flush()
    proc.stdin.close()
    if proc.wait(timeout=5):raise RuntimeError('fixture failed')
 (root/'done.txt').write_text(os.environ['SARATHI_RUN']+' '+str(len(cases)))
if os.getenv('SARATHI_RUN'):
 try:run()
 except Exception:traceback.print_exc()
 finally:robot.simulationQuit(0)
else:print('Use test_connected.ps1 -Webots from the Sarathi root')
