"""Camera-only route experiment. No depth, floor or motor inputs or permits."""
from engine import COLUMN, CAMERA_AGE, delta, heading, hold, corridor_obstacle
from path_recovery import gps_target
from indoor_route import indoor_target


def camera_route(sample, camera, previous, now):
    if (not sample.get("orientation_available") or not heading(sample.get("yaw_deg"))
            or type(sample.get("at_ms")) is not int or not 0 <= now-sample["at_ms"] <= 550):
        return hold("orientation_unknown"), None
    if (not isinstance(camera, dict) or type(camera.get("at_ms")) is not int
            or not 0 <= now-camera["at_ms"] < CAMERA_AGE
            or not heading(camera.get("yaw_deg")) or abs(delta(camera["yaw_deg"],sample["yaw_deg"]))>4):
        return hold("stale_or_misaligned_camera"), None
    if camera.get("problem"):
        return hold(camera["problem"]), None
    blocked=camera.get("blocked")
    if not isinstance(blocked,list) or len(blocked)!=4 or any(type(x) is not bool for x in blocked):
        return hold("vision_unknown"), None
    indoor=sample.get("indoor_tracking") is True
    route, problem=(indoor_target(sample,camera,now,delta) if indoor else gps_target(sample,camera,now,delta))
    if problem:
        return hold(problem), None
    yaw=sample["yaw_deg"]
    if indoor and route["near_destination"]:
        current={"at":camera["at_ms"],"arrival":True}
        cue=hold("indoor_arrival_confirming")
        cue["path"]={**route,"phase":"arrival_confirming"}
        if previous and previous.get("arrival") and 0<current["at"]-previous["at"]<=2000:
            cue["reason"]="indoor_arrived";cue["path"]["phase"]="arrived"
        return cue,current
    if previous and previous.get("arrival"):previous=None
    ahead=any(blocked[1:3])
    choices=[i for i in range(3) if not any(blocked[i:i+2])]
    state="detour" if ahead else "following" if route["on_path"] and route["aligned"] else "rejoining"
    cue=hold("camera_obstacle" if ahead else "camera_view_unknown")
    cue["path"]={**route,"phase":state}
    cue["corridor_context"]={"cause":corridor_obstacle(camera) if ahead else "path_recovery" if state=="rejoining" else "opening_ahead","front_mm":None}
    if not choices:
        return cue,None
    bearings=[(yaw+(i-1)*COLUMN)%360 for i in range(3)]
    goal=route["target_bearing"]
    correction=delta(goal,yaw)
    index=1 if 1 in choices and abs(correction)<=10 else min(choices,key=lambda i:(abs(delta(bearings[i],goal)),abs(i-1)))
    if not ahead and abs(correction)>10 and (index==1 or abs(delta(bearings[index],goal))>=abs(correction)):
        if 1 in choices and abs(delta(route["reference_yaw"],yaw))<=10:
            goal=yaw;index=1;cue["path"]["phase"]="passing_obstacle";cue["corridor_context"]["cause"]="passing_obstacle"
        else:
            cue["reason"]="return_path_blocked";cue["path"]["phase"]="blocked";return cue,None
    selected=goal if index==1 and abs(delta(goal,yaw))<=10 else bearings[index]
    turn=round(delta(selected,yaw))
    if abs(turn)<5:turn=0
    current=dict(at=camera["at_ms"],yaw=yaw,index=index,turn=turn)
    if (not previous or not 0<current["at"]-previous["at"]<=2000
            or current["index"]!=previous["index"] or abs(delta(yaw,previous["yaw"]))>4
            or abs(turn-previous["turn"])>3):
        cue["reason"]="corridor_confirming";return cue,current
    cue.update(reason="camera_inspection_candidate",camera_at_ms=camera["at_ms"],
               corridor=dict(turn_deg=turn,bearing_deg=selected,expires_ms=min(camera["at_ms"]+CAMERA_AGE,now+350)))
    return cue,current
