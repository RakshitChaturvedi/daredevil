"""Private loopback phone-only GPS/CV experiment, with local YOLO and HeiGIT."""
import argparse
import base64
import json
import os
import threading
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import sys
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageStat

sys.path.insert(0,str(Path(__file__).resolve().parent / "src"))
from camera_route import camera_route
from gps_route import point, RouteUnavailable, request_route
from google_route import google_request
from phone_api import ASSETS, LIMIT, dispatch, response
from service import clock
from engine import CAMERA_AGE, decide, hold


class LocalVision:
    def __init__(self, weights):
        from ultralytics import YOLO
        self.model=YOLO(str(weights))
        self.lock=threading.Lock()

    def detect(self, data):
        with Image.open(BytesIO(data),formats=["JPEG"]) as source:
            if not 128<=source.width<=1280 or not 96<=source.height<=960:
                raise ValueError("Invalid image size")
            image=source.convert("RGB")
        light=ImageStat.Stat(image.convert("L")).mean[0]
        result=dict(blocked=[False]*4,objects=[],problem=None,crossing=False)
        if not 18<light<242:
            result["problem"]="poor_image";return result
        with self.lock:
            prediction=self.model.predict(image,imgsz=416,conf=.30,verbose=False,device="cpu")[0]
        for box in prediction.boxes:
            name=prediction.names[int(box.cls.item())]
            left,top,right,bottom=map(float,box.xyxyn[0].tolist())
            left,top,right,bottom=max(0,left),max(0,top),min(1,right),min(1,bottom)
            if right<=left or bottom<=top:continue
            result["objects"].append(dict(name=name,left=left,top=top,right=right,bottom=bottom))
            if name in {"traffic light","stop sign"}:result["crossing"]=True
            for i in range(4):
                if left<(i+1)/4 and right>i/4:result["blocked"][i]=True
        return result


class BleRelay:
    """On-demand read-only BLE reader for private phone clients."""
    def __init__(self, python):
        self.python=python;self.lock=threading.Lock();self.process=None
        self.last_request=0;self.latest=None;self.received=0

    def snapshot(self):
        with self.lock:
            self.last_request=time.monotonic()
            if self.process is None or self.process.poll() is not None:
                self.latest=None
                self.process=subprocess.Popen([str(self.python),str(Path(__file__).with_name("ble_relay.py"))],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                threading.Thread(target=self.read,args=(self.process,),daemon=True).start()
            age=int((time.monotonic()-self.received)*1000)
            return {"rows":self.latest if self.latest and age<350 else [],"age_ms":age}

    def read(self,process):
        try:
            for line in process.stdout:
                rows=json.loads(line)
                with self.lock:
                    if time.monotonic()-self.last_request>12:
                        process.terminate();break
                    if self.process is process:
                        self.latest=rows;self.received=time.monotonic()
        finally:
            with self.lock:
                if self.process is process:self.latest=None


class PhoneCameraBench:
    name="Local YOLO11n camera test"

    def __init__(self,vision,key,google_key=None,amazon_key=None,amazon_region="ap-south-1",amazon_env_file=None):
        self.vision=vision;self.key=key;self.google_key=google_key;self.amazon_key=amazon_key;self.amazon_region=amazon_region;self.amazon_env_file=amazon_env_file;self.lock=threading.Lock();self.scans={}

    def state(self,scan):
        now=clock()
        self.scans={k:v for k,v in self.scans.items() if now-v["seen"]<120000}
        if scan not in self.scans and len(self.scans)>=8:self.scans.pop(min(self.scans,key=lambda k:self.scans[k]["seen"]))
        state=self.scans.setdefault(scan,{})
        state["seen"]=now
        return state

    def photo(self,event,reference):
        at=event["at_ms"]
        with self.lock:
            state=self.state(event["scan"])
            if reference or at<=state.get("photo_at",-1) or not 0<=clock()-at<CAMERA_AGE:
                return dict(stored=False,problem="stale_vision")
            state["photo_at"]=at;state["camera"]=None
        try:frame=self.vision.detect(base64.b64decode(event["image_b64"],validate=True))
        except (ValueError,OSError):return dict(stored=False,problem="invalid_image")
        frame.update(at_ms=at,yaw_deg=event["yaw_deg"])
        with self.lock:
            state=self.state(event["scan"])
            if state.get("photo_at")!=at or clock()-at>=CAMERA_AGE:return dict(stored=False,problem="stale_vision")
            state["camera"]=frame
        return dict(stored=True,**frame)

    def guide(self,body):
        with self.lock:
            state=self.state("phone_"+body["scan"])
            at=body.get("at_ms")
            if type(at) is not int or at<=state.get("guide_at",-1):return hold("out_of_order")
            state["guide_at"]=at
            cue,history=camera_route(body,state.get("camera"),state.get("history"),clock())
            state["history"]=history
            return cue

    def sensor(self,sample):
        with self.lock:
            state=self.state(sample["scan"])
            at=sample.get("at_ms")
            if type(at) is not int or at<=state.get("sensor_at",-1) or at>clock():
                return hold("out_of_order")
            state["sensor_at"]=at
            result,history=decide(sample,state.get("camera"),state.get("sensor_history",[]),clock())
            if history:
                front,floor=sample["front"],sample["floor"]
                old=state.get("sensor_last")
                if old and (front["session"]!=old[0] or floor["seq"]<=old[1] or floor["tick_ms"]<=old[2]):
                    state["sensor_history"]=[]
                    return hold("out_of_order")
                state["sensor_last"]=(front["session"],front["seq"],front["tick_ms"])
            state["sensor_history"]=history
            if result.get("corridor") and clock()>=result["corridor"]["expires_ms"]:
                return hold("expired")
            return result

    def route(self,body):
        provider=body.get("provider","heigit")
        if provider=="google":return google_request(body,self.google_key)
        if provider=="amazon":
            key=self.amazon_key
            if not key and self.amazon_env_file and self.amazon_env_file.is_file():
                key=next((line.split("=",1)[1].strip().strip('"').strip("'") for line in self.amazon_env_file.read_text(encoding="utf-8-sig").splitlines() if line.startswith("AMAZON_LOCATION_API_KEY=")),None)
            if not key:raise RouteUnavailable("Amazon Location is not configured. Add the restricted Amazon Location API key.")
            import boto3
            from botocore import UNSIGNED
            from botocore.config import Config
            from botocore.exceptions import BotoCoreError, ClientError
            config=Config(signature_version=UNSIGNED,connect_timeout=3,read_timeout=9,retries={"total_max_attempts":1})
            try:
                result=request_route(body,lambda name:boto3.client(name,region_name=self.amazon_region,config=config),key)
                return {**result,"provider":"amazon"}
            except (BotoCoreError,ClientError) as exc:
                code=exc.response.get("Error",{}).get("Code","service") if isinstance(exc,ClientError) else "network"
                raise RouteUnavailable(f"Amazon Location request failed ({code}). Check the key permissions and region.") from exc
        if provider!="heigit":raise ValueError("Unknown route provider")
        if not self.key:raise RouteUnavailable("HeiGIT is not configured.")
        origin=point(body.get("origin"));headers={"Authorization":self.key}
        action=body.get("action")
        if action=="search":
            query=body.get("destination")
            if not isinstance(query,str) or not 1<=len(query.strip())<=200:raise ValueError("Invalid destination")
            r=requests.get("https://api.heigit.org/pelias/v1/search",headers=headers,params={"text":query,"focus.point.lon":origin[0],"focus.point.lat":origin[1],"boundary.circle.lon":origin[0],"boundary.circle.lat":origin[1],"boundary.circle.radius":45,"size":3},timeout=12)
            r.raise_for_status()
            return dict(places=[dict(label=f["properties"]["label"],point=point(f["geometry"]["coordinates"])) for f in r.json()["features"]])
        if action!="plan":raise ValueError("Invalid routing action")
        destination=point(body.get("destination"))
        r=requests.post("https://api.heigit.org/openrouteservice/v2/directions/foot-walking/geojson",headers=headers,json={"coordinates":[origin,destination],"instructions":True},timeout=12)
        r.raise_for_status();features=r.json().get("features",[])
        if not features:raise ValueError("No walking route found")
        feature=features[0];geometry=[point(v) for v in feature["geometry"]["coordinates"]]
        steps=[dict(index=s["way_points"][0],instruction=s["instruction"],type=s["type"]) for leg in feature["properties"]["segments"] for s in leg["steps"]]
        return dict(geometry=geometry,steps=steps,duration_s=feature["properties"]["summary"]["duration"],destination=destination)


class Handler(BaseHTTPRequestHandler):
    def serve(self):
        path=urlsplit(self.path).path
        host=self.headers.get("Host","")
        allowed={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}",self.server.public_host}
        if host not in allowed:return self.send_error(403)
        headers={k.lower():v for k,v in self.headers.items()}
        if self.command=="POST":
            if self.headers.get("Origin") not in {f"http://{host}",f"https://{host}"} or headers.get("x-sarathi")!="bench":return self.send_error(403)
        try:
            length=int(self.headers.get("Content-Length",0))
            if not 0<=length<=LIMIT:return self.send_error(413)
            data=self.rfile.read(length)
            if self.command=="POST" and path in ("/api/route","/api/camera-guide","/api/relay"):
                body=json.loads(data)
                if not isinstance(body,dict):raise ValueError("Invalid body")
                if path=="/api/route":value=self.server.bench.route(body)
                elif path=="/api/relay":
                    if not self.server.relay: return self.send_error(503)
                    value=self.server.relay.snapshot()
                else:
                    import re
                    if not re.fullmatch(r"[a-f0-9]{32}",str(body.get("scan",""))):raise ValueError("Invalid scan")
                    value=self.server.bench.guide(body)
                result=response(200,value)
            elif path in ASSETS or path in ("/api/status","/api/vision","/api/guide"):
                result=dispatch(self.command,path,headers,data,self.server.bench,None)
            else:result=response(404,{})
        except RouteUnavailable as exc:result=response(422,{"error":str(exc)})
        except (ValueError,KeyError,TypeError):result=response(400,{"error":"Invalid or unavailable route request."})
        except requests.RequestException as exc:result=response(503,{"error":f"Routing provider unavailable ({exc.response.status_code if exc.response is not None else 'network'})."})
        except Exception:result=response(503,{"error":"Camera test service unavailable."})
        content=result["body"].encode();self.send_response(result["statusCode"])
        for k,v in result["headers"].items():self.send_header(k,v)
        self.send_header("Content-Length",str(len(content)));self.end_headers();self.wfile.write(content)
    do_GET=do_POST=serve
    def log_message(self,*args):pass


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--port",type=int,default=8791);parser.add_argument("--weights",type=Path,required=True);parser.add_argument("--public-host",required=True);parser.add_argument("--ors-env-file",type=Path);parser.add_argument("--ble-python",type=Path);parser.add_argument("--google-env-file",type=Path);parser.add_argument("--amazon-env-file",type=Path);parser.add_argument("--amazon-region",default="ap-south-1")
    args=parser.parse_args();key=os.environ.get("ORS_API_KEY")
    if not key and args.ors_env_file:
        key=next((line.split("=",1)[1].strip().strip('"').strip("'") for line in args.ors_env_file.read_text().splitlines() if line.startswith("ORS_API_KEY=")),None)
    google_key=os.environ.get("GOOGLE_MAPS_API_KEY")
    if not google_key and args.google_env_file:
        google_key=next((line.split("=",1)[1].strip().strip('"').strip("'" ) for line in args.google_env_file.read_text().splitlines() if line.startswith("GOOGLE_MAPS_API_KEY=")),None)
    amazon_key=os.environ.get("AMAZON_LOCATION_API_KEY")
    if not amazon_key and args.amazon_env_file:
        amazon_key=next((line.split("=",1)[1].strip().strip('"').strip("'") for line in args.amazon_env_file.read_text(encoding="utf-8-sig").splitlines() if line.startswith("AMAZON_LOCATION_API_KEY=")),None)
    if not key and not google_key and not amazon_key:print("No route-provider keys configured; indoor modes remain available.",flush=True)
    vision=LocalVision(args.weights)
    # Warm the detector before accepting phone requests.
    vision.model.predict(Image.new("RGB",(416,416),"gray"),imgsz=416,device="cpu",verbose=False)
    with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
        server.bench=PhoneCameraBench(vision,key,google_key,amazon_key,args.amazon_region,args.amazon_env_file);server.public_host=args.public_host;server.relay=BleRelay(args.ble_python) if args.ble_python else None
        print(f"Phone-only GPS/CV server ready on 127.0.0.1:{args.port}",flush=True);server.serve_forever()

if __name__=="__main__":main()
