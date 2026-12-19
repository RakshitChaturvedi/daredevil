"""Indoor camera-only path target in a manually calibrated local coordinate frame."""
import math
from vision import number
from path_recovery import route_target


def indoor_target(sample, camera, now, delta):
    length=sample.get("indoor_distance_m")
    if not number(length) or not .5<=length<=9:
        return None,"indoor_route_unknown"
    if camera.get("crossing") is True:
        return None,"crossing_requires_confirmation"
    route,problem=route_target(sample,now,delta)
    if problem:
        return None,problem
    x,y=route["cross_track_m"],route["along_track_m"]
    remaining=math.hypot(x,length-y)
    route.update(source="indoor",remaining_m=remaining,route_length_m=length)
    # The route is a straight segment. After a detour, aim back at the line;
    # within two metres of its end, aim directly toward the selected endpoint.
    if length-y<=2 and remaining>.05:
        route["target_bearing"]=(route["reference_yaw"]+math.degrees(math.atan2(-x,length-y)))%360
    route["on_path"]=abs(x)<=.35 and y<=length+.5
    route["aligned"]=abs(delta(route["target_bearing"],sample["yaw_deg"]))<=6
    route["near_destination"]=remaining<=min(.5,length*.25) and y>.1 and route["uncertainty_m"]<=.8
    return route,None
