import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent / "src"))
from camera_route import camera_route


def frame(at,blocked=(False,False,False,False),local_x=None,crossing=False):
    packet=dict(at_ms=at,yaw_deg=0,orientation_available=True,gps_goal=dict(at_ms=at,bearing=0,
        reference_yaw=0,cross_track_m=0,accuracy_m=4,remaining_m=100,progress_m=10,crossing=crossing))
    if local_x is not None:packet.update(path_tracking=True,path_pose=dict(valid=True,at_ms=at,x_m=local_x,y_m=3,reference_yaw=0,uncertainty_m=.1))
    image=dict(at_ms=at,yaw_deg=0,blocked=list(blocked),problem=None,objects=[])
    return packet,image


def confirmed(at,**kwargs):
    packet,image=frame(at,**kwargs);_,state=camera_route(packet,image,None,at+5)
    packet,image=frame(at+300,**kwargs);return camera_route(packet,image,state,at+305)[0]


def test_camera_only_detour_recovery_keeps_motor_and_depth_unavailable():
    result=confirmed(10000,blocked=(True,True,False,False))
    assert result['path']['phase']=='detour' and result['corridor']['turn_deg']==15
    assert 'motor_preview' not in result['corridor'] and result['corridor_context']['front_mm'] is None
    result=confirmed(13000,local_x=1.2)
    assert result['path']['phase']=='rejoining' and result['corridor']['turn_deg']==-15
    result=confirmed(15000,blocked=(True,False,False,False),local_x=1.2)
    assert result['path']['phase']=='passing_obstacle' and result['corridor']['turn_deg']==0
    result=confirmed(17000,local_x=.05)
    assert result['path']['phase']=='following' and result['corridor']['turn_deg']==0


def test_camera_only_crossing_stale_and_all_blocked_hold():
    assert confirmed(10000,crossing=True)['reason']=='crossing_requires_confirmation'
    all_blocked=confirmed(11000,blocked=(True,True,True,True))
    assert all_blocked['action']=='HOLD' and 'corridor' not in all_blocked
    packet,image=frame(12000);image['at_ms']=10000
    assert camera_route(packet,image,None,12005)[0]['reason']=='stale_or_misaligned_camera'
