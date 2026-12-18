"""Generate a three-page PDF and three standalone PNGs from verified simulations."""
from compare_wall import *
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
import pypdfium2 as pdfium
out=root/'figures'
out.mkdir(exist_ok=True)
delta=compare()
summary=read('summary.csv')
assert len(summary)==56 and all(r['pass']=='True' and not r['finding'] for r in summary)
path=out/'Sarathi-Webots.pdf'
c=Canvas(str(path),pagesize=(1050,650))
c.setTitle('Sarathi | Wall and step classification in Webots')
ink='#10283F';muted='#455F74';teal='#007665';blue='#245AC2';rust='#B64219';line='#D4DFE6';pale='#EDF4F6'
def box(x,y,w,h,color):
 c.setFillColor(HexColor(color));c.rect(x,650-y-h,w,h,fill=1,stroke=0)
def rule(x,y,u,v,color=line,w=1):
 c.setStrokeColor(HexColor(color));c.setLineWidth(w);c.line(x,650-y,u,650-v)
def text(x,y,s,size=15,color=ink,bold=False,align='left'):
 c.setFont('Helvetica-Bold' if bold else 'Helvetica',size)
 c.setFillColor(HexColor(color))
 fn={'left':c.drawString,'center':c.drawCentredString,'right':c.drawRightString}[align]
 fn(x,650-y,str(s))
def start(n,title,sub):
 box(0,0,1050,650,'#FFFFFF')
 box(0,0,1050,6,teal)
 text(44,39,'SARATHI   /   WEBOTS R2027a     +     SENSOR FUSION',12,teal,True)
 text(1006,39,'SIMULATION RESULTS     /     0'+str(n),12,muted,True,'right')
 text(44,87,title,32,ink,True)
 text(44,117,sub,16,muted)
def end(a,b):
 rule(44,579,1006,579)
 text(44,602,a,13,muted)
 text(44,624,b,13,muted)
 c.showPage()
def rows(scene,db=new):return [r for (name,k),r in db.items() if name==scene]
start(1,'Sarathi passed all 56 scenarios after the wall fix',
 'The updated engine passed the full suite. Six scenes changed labels, and their motor commands stayed the same.')
for i,(v,k) in enumerate([('55 to 56','Scenarios passing out of 56'),(str(sum(delta.values())),'Corrected frame labels'),('0 of 1,177','Motor commands changed')]):
 x=44+i*325
 box(x,146,311,89,pale);text(x+16,188,v,32,teal,True);text(x+16,217,k,15,ink)
text(44,274,'False step warnings in the six affected scenes',20,ink,True)
text(44,298,'Number of sampled frames with a possible-step label before and after the change',14,muted)
text(801,321,'Before',13,rust,True,'right');text(906,321,'After',13,teal,True,'right');text(1004,321,'Frames',13,muted,True,'right')
for i,(key,label) in enumerate(zip(scenes,['Wall at 0.40 m/s','Wall at 0.75 m/s','Wall at 1.20 m/s','Blocked path','Close obstacle','Floor beam obstructed'])):
 y=346+34*i
 prior,after=[sum(r['alert']=='possible_step' for r in rows(key,d)) for d in [old,new]]
 text(44,y,label);box(249,y-12,453,13,pale);box(249,y-12,453*prior/22,13,rust)
 for x,v,col in [(801,prior,rust),(906,after,teal),(1004,len(rows(key)),muted)]:text(x,y,v,16,col,True,'right')
text(44,553,'All 82 corrected frames retained zero motor duty. The other 50 scenarios kept every original label.',15,teal,True)
end('Matched runs used the same 1,177 inputs, sampled every 128 ms. Counts are repeated frames, not independent encounters.',
    'Source: Sarathi Webots regression logs. Results cover simulated commands and labels, not physical walking performance.')
start(2,'The forward grid separates a wall from a raised step',
 'At 1.20 m/s and 732 mm from the target, the floor sensor returned 936 mm in both scenes.')
for j,(name,subject,call) in enumerate([('wall_1200','Wall','Obstacle'),('step12_1200','12 cm step','Possible step')]):
 x=44+494*j
 r=next(r for r in rows(name) if r['axle_mm']=='732')
 assert r['alert']==('obstacle' if j==0 else 'possible_step')
 text(x,164,subject,21,ink,True)
 text(x+459,164,call,18,teal,True,'right')
 text(x,191,'Forward depth by zone (mm)',14,muted)
 for i in range(16):
  z=int(r['g'+str(i)]);xx=x+i%4*116;yy=206+i//4*46
  hit=i%4 in (1,2) and abs(z-910)<=65
  box(xx,yy,111,41,teal if hit else '#D8E8F9' if z<1200 else pale)
  text(xx+55,yy+27,z,17,'#FFFFFF' if hit else ink,hit,'center')
 text(x,419,'Before',14,muted);text(x+84,419,'Possible step',16,rust if not j else ink,True)
 text(x,446,'After',14,muted);text(x+84,446,call,16,teal,True)
 text(x+459,446,'Motor off',15,ink,True,'right')
box(44,472,962,88,pale)
text(60,499,'The floor reading projects to 910 mm along the forward axis.',17,ink,True)
text(60,523,'Green cells are central readings within 65 mm of that estimate. Two adjacent matches in one column indicate',15,ink)
text(60,545,'a vertical face. The step leaves the upper view open. Both classifications keep steering inhibited.',15,ink)
end('Source: Sarathi Webots 1.20 m/s approaches. Each grid cell uses the nearest of four simulated forward rays.',
    'The estimate assumes a 24-degree downward beam and a 54 mm offset. The 65 mm tolerance needs physical calibration.')
start(3,'All 12 approaches identified the hazard before 600 mm',
 'Distance from the wheel axle to the hazard when the correct class first appeared. Larger values give earlier notice.')
X=lambda v:300+(v-500)*1.36
for m in [500,600,700,800,900,1000]:
 x=X(m);rule(x,180,x,504,rust if m==600 else line,1.6 if m==600 else 1);text(x,169,str(m),14,muted,False,'center')
text(44,169,'Hazard and approach speed',14,muted,True)
for j,(kind,title,alert) in enumerate([('wall','Wall','obstacle'),('step12','12 cm step','possible_step'),('drop10','10 cm drop','possible_drop'),('drop20','20 cm drop','possible_drop')]):
 for i,speed in enumerate([400,750,1200]):
  key=f'{kind}_{speed}';g=rows(key)
  first=int(next(r['axle_mm'] for r in g if r['alert'] not in ['caution','unknown','clear']))
  hit=int(next(r['axle_mm'] for r in g if r['alert']==alert))
  assert hit>=600
  y=197+j*82+i*22
  if i==1:text(44,y+5,title,15,ink,True)
  text(259,y+5,f'{speed/1000:.2f} m/s',13,muted,False,'right')
  rule(X(hit),y,X(first),y,'#8095A9',2)
  if hit!=first:box(X(first)-4,y-4,8,8,blue)
  c.setFillColor(HexColor(teal));c.circle(X(hit),650-y,5,fill=1,stroke=0)
  text(X(hit)-10,y+5,hit,13,teal,True,'right')
  if hit!=first:text(X(first)+10,y+5,first,13,blue,True)
text(44,532,'Green dot = correct class (mm)',14,teal,True);text(308,532,'Blue square = earlier sonar warning',14,blue,True);text(1006,532,'Orange line = 600 mm target',14,rust,True,'right')
text(44,558,'The shortest lead was 732 mm. All three flat-ground controls stayed free of hazard warnings.',15,ink,True)
end('Source: Sarathi Webots, 12 prescribed approaches and 3 flat controls. Sampling every 128 ms affects the measured distances.',
    'The 600 mm target is a simulation benchmark. It does not establish safe stopping distance or user response time.')
c.save()
doc=pdfium.PdfDocument(str(path))
for page,name in enumerate(['01-outcomes','02-wall-vs-step','03-warning-distances']):
 doc[page].render(scale=2).to_pil().save(out/(name+'.png'))
print(path)
