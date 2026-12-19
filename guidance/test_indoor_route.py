import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent / "src"))
from camera_route import camera_route


def frame(at,x=0,y=0,yaw=0,length=4,blocked=(False,False,False,False),uncertainty=.1,valid=True):
    packet=dict(at_ms=at,yaw_deg=yaw,orientation_available=True,indoor_tracking=True,indoor_distance_m=length,
                path_pose=dict(valid=valid,at_ms=at,x_m=x,y_m=y,reference_yaw=0,uncertainty_m=uncertainty))
    image=dict(at_ms=at,yaw_deg=yaw,blocked=list(blocked),problem=None,objects=[])
    return packet,image


def confirmed(at,**kwargs):
    packet,image=frame(at,**kwargs);_,state=camera_route(packet,image,None,at+5)
    packet,image=frame(at+300,**kwargs);return camera_route(packet,image,state,at+305)[0]


def test_indoor_route_without_gps_detour_and_return():
    start=confirmed(10000)
    assert start['path']['phase']=='following' and start['path']['remaining_m']==4
    detour=confirmed(11000,y=1,blocked=(True,True,False,False))
    assert detour['path']['phase']=='detour' and detour['corridor']['turn_deg']==15
    rejoin=confirmed(12000,x=.9,y=1.5)
    assert rejoin['path']['phase']=='rejoining' and rejoin['corridor']['turn_deg']==-15
    recovered=confirmed(13000,x=.1,y=2.4)
    assert recovered['path']['phase']=='following' and recovered['corridor']['turn_deg']==0
    arrival=confirmed(14000,x=.1,y=3.8)
    assert arrival['reason']=='indoor_arrived' and 'corridor' not in arrival


def test_indoor_requires_actual_displacement_fresh_estimate_and_valid_length():
    assert confirmed(10000,length=.5)['reason']!='indoor_arrived'
    assert confirmed(11000,y=4,valid=False)['reason']=='path_tracking_unknown'
    assert confirmed(12000,y=4,uncertainty=.9)['reason']=='path_tracking_unknown'
    assert confirmed(13000,length=0)['reason']=='indoor_route_unknown'
    packet,image=frame(14000,y=4);result,_=camera_route(packet,image,None,14005)
    assert result['reason']=='indoor_arrival_confirming'
    assert 'corridor' not in result
