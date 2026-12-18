"""Compare identical Webots sensor traces. Exit nonzero for unexpected differences."""
import csv,collections
from pathlib import Path
root=Path(__file__).resolve().parent
def read(name):
 with (root/name).open(newline='') as f:return list(csv.DictReader(f))
def indexed(name):
 rows=read(name)
 d={(x['scene'],int(x['frame'])):x for x in rows}
 if len(d)!=len(rows):raise ValueError('duplicate frames')
 return d
old=indexed('baseline_wall/frames.csv')
new=indexed('frames.csv')
scenes=['wall_400','wall_750','wall_1200','blocked','close','occlusion']
def compare():
 if old.keys()!=new.keys() or len(old)!=1177:raise ValueError('unmatched frames')
 changes=collections.Counter()
 unexpected=[]
 for key,x in old.items():
  y=new[key]
  diff={c for c in x if x[c]!=y[c] and c!='cpu_ns'}
  if not diff:continue
  changes[key[0]]+=1
  if (key[0] not in scenes or diff!={'reason','alert'} or
      (x['alert'],y['alert'],y['reason'],y['pwm'])!=('possible_step','obstacle','vertical_face','0')):
   unexpected.append((key,sorted(diff)))
 with (root/'comparison.csv').open('w',newline='') as f:
  w=csv.writer(f);w.writerow(['scene','frames','label_changes','motor_changes'])
  for name,n in collections.Counter(k[0] for k in old).items():
   w.writerow([name,n,changes[name],sum(any(old[k][c]!=new[k][c] for c in ['request','pwm']) for k in old if k[0]==name)])
 if unexpected or set(changes)!=set(scenes):raise ValueError(('unexpected regression',unexpected[:6],changes))
 print(f'{len(new)} matching samples, {sum(changes.values())} relabeled, all motor commands identical')
 return changes
if __name__=='__main__':compare()
