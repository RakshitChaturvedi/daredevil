import sys
import json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from phone_camera_server import PhoneCameraBench
from phone_api import dispatch
from scenarios import inputs


def test_local_hardware_indoor_recovery_and_floor_veto():
    bench=PhoneCameraBench(None,None); scan="a"*32
    headers={"x-sarathi":"bench","content-type":"application/json"}
    def step(at,columns=(2300,2300,2300,2300),x=.1,y=1,floor=1100,timing="device"):
        sample,camera=inputs(0,at,columns,floor_mm=floor)
        # The HTTP adapter reverses the grid into handle orientation.
        sample["front"]["raw_mm"].reverse()
        sample.update(scan=scan,mode="corridor",timing=timing,orientation_available=True,
                      indoor_tracking=True,indoor_distance_m=4,
                      path_pose=dict(valid=True,at_ms=at,x_m=x,y_m=y,reference_yaw=0,uncertainty_m=.1))
        with patch("phone_camera_server.clock",return_value=at+10):
            bench.state("phone_"+scan)["camera"]=camera
            result=dispatch("POST","/api/guide",headers,json.dumps(sample),bench,None)
        assert result["statusCode"]==200
        return json.loads(result["body"])
    step(10000);assert step(10300)["path"]["phase"]=="following"
    step(10600,columns=(850,850,2300,2300));assert step(10900,columns=(850,850,2300,2300))["corridor"]["turn_deg"]==15
    step(11200,x=1.2,y=2);assert step(11500,x=1.2,y=2)["corridor"]["turn_deg"]==-15
    assert step(11800,floor=1400)["reason"]=="possible_drop"
    assert step(12100,timing="arrival")["reason"]=="arrival_only"
    step(12400,x=.1,y=3.8);assert step(12700,x=.1,y=3.8)["reason"]=="indoor_arrived"
