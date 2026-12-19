from controller import Supervisor
from pathlib import Path
import subprocess,os,csv,traceback
root=Path(__file__).resolve().parents[2]
r=Supervisor()
def test():
 def sensor(name):
    s=r.getDevice(name);s.enable(16);return s
 grid=[sensor('f%d%d'%divmod(i,8)) for i in range(64)]
 sonar=sensor('sonar');floor=sensor('down');enc=sensor('encoder')
 motor=r.getDevice('lateral');motor.setPosition(float('inf'));motor.setVelocity(0)
 def pos(key,*xyz):r.getFromDef(key).getField('translation').setSFVec3f(list(xyz))
 faults=dict(stop=1,stall=2,disconnect=4,stale=8,partial=16,freeze=32)
 with subprocess.Popen([str(root/'host.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc,open(root/'frames.csv','w',newline='') as f,open(root/'summary.csv','w',newline='') as s:
    w=csv.writer(f);summary=csv.writer(s)
    w.writerow('scene frame time floor sonar alert left right request reason pwm expired encoder'.split())
    summary.writerow('scene min_pwm max_pwm final_reason pass'.split())
    for scene in ['sonar_only','unconfirmed','clear','left_gap','right_gap','blocked','center','reverse','jitter','drop','rise','occlusion','close',*faults]:
      history=[];angles=[];motor.setVelocity(0)
      for k in range(22):
        fault=k>=11
        pos('CANE',-.74,0,0)
        pos('DECK',-1.9,0,-.1)
        pos('LANDING',1.1,0,-.1+(-.2 if scene=='drop' else .12 if scene=='rise' else 0)*fault)
        pos('BOX',.1,0 if scene=='blocked' else 5,.45)
        y=5 if scene in ('clear','blocked') else -.19 if scene=='left_gap' or scene=='reverse' and fault else 0 if scene=='center' else .005*(-1)**k if scene=='jitter' else .19
        pos('T5',-.53 if scene=='close' else .1,y, .7 if scene=='occlusion' and fault else 1.04)
        pos('T1',-.13,0 if scene not in ('clear','unconfirmed','close') else 6,.18)
        if scene=='sonar_only':pos('T5',.1,5,.7)
        for i in range(8):
          if r.step(16)<0:raise SystemExit
        t=round(r.getTime()*1000);down=round(floor.getValue()*1000)
        a=[round(x.getValue()*1000) for x in grid]
        g=[min(a[16*i+2*j+q] for q in (0,1,8,9)) for i in range(4) for j in range(4)]
        us=round(sonar.getValue()*1000)
        print("web",k,t,faults.get(scene,0)*fault,down,us,*g,file=proc.stdin,flush=True)
        row=proc.stdout.readline().strip().split(',')
        duty=int(row[-2]);assert int(row[-1])==0 and abs(duty)<=64
        motor.setVelocity(duty/255*6.28)
        w.writerow([scene,k,t,down,us,*row,enc.getValue()])
        history.append(duty);angles.append(enc.getValue())
      h=history
      ok=not any(h) if scene in ('sonar_only','unconfirmed','clear','blocked','center','jitter','close') else min(h[2:])>0 if scene=='right_gap' else max(h[2:])<0 if scene=='left_gap' else max(h[:11])>0 and (h[11]==0 and max(h[14:])<0 if scene=='reverse' else not any(h[11:]))
      if scene in ("left_gap","right_gap"):ok &= (angles[-1]-angles[1])*h[-1]>0
      if scene in ("drop","rise","occlusion"):ok &= row[-3]=="ground"
      if scene=="reverse":ok &= h[10]>0 and h[12]<0
      if scene in ("left_gap","right_gap"):ok &= all(abs(b-a)<=12 for a,b in zip(h,h[1:]))
      if scene=="sonar_only":ok &= row[0]=="6"
      if scene=="unconfirmed":ok &= row[0]=="7"
      summary.writerow([scene,min(h),max(h),row[-3],ok]);s.flush()
    proc.stdin.close()
 (root/'done.txt').write_text(os.environ['SARATHI_RUN'])
try:test()
except Exception:traceback.print_exc()
finally:r.simulationQuit(0)


