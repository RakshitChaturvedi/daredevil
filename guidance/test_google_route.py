import sys
from pathlib import Path
from unittest.mock import Mock
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from google_route import google_request,decode_polyline
from gps_route import RouteUnavailable


def test_polyline_and_google_places_response():
    assert decode_polyline('_p~iF~ps|U_ulLnnqC_mqNvxq`@')==[[-120.2,38.5],[-120.95,40.7],[-126.453,43.252]]
    response=Mock();response.json.return_value={"places":[{"id":"place-1","displayName":{"text":"Metro Station"},"formattedAddress":"Hyderabad","location":{"latitude":17.5,"longitude":78.4}}]}
    post=Mock(return_value=response)
    result=google_request({"action":"search","origin":[78.37,17.49],"destination":"Metro"},"test-key",post)
    assert result["places"][0]["point"]==[78.4,17.5]
    assert result["places"][0]["place_id"]=="place-1"
    assert post.call_args.kwargs["json"]["locationBias"]["circle"]["center"]=={"latitude":17.49,"longitude":78.37}


def encode(points):
    out=[];lat=lng=0
    for x,y in points:
        a,b=round(y*100000),round(x*100000)
        for diff in (a-lat,b-lng):
            v=~(diff<<1) if diff<0 else diff<<1
            while v>=32:out.append(chr((32|(v&31))+63));v>>=5
            out.append(chr(v+63))
        lat,lng=a,b
    return ''.join(out)


def test_google_walking_route_step_indices_and_place_id():
    a,b,c=[78.37,17.49],[78.3701,17.49],[78.3701,17.4901]
    response=Mock();response.json.return_value={"routes":[{"duration":"20s","distanceMeters":21,"legs":[{"steps":[
        {"polyline":{"encodedPolyline":encode([a,b])},"navigationInstruction":{"instructions":"Head east","maneuver":"DEPART"}},
        {"polyline":{"encodedPolyline":encode([b,c])},"navigationInstruction":{"instructions":"Turn left","maneuver":"TURN_LEFT"}}]}]}]}
    post=Mock(return_value=response);route=google_request({"action":"plan","origin":a,"destination":c,"place_id":"place-1"},"test-key",post)
    assert route["geometry"]==[a,b,c] and [s["index"] for s in route["steps"]]==[0,1,2]
    assert post.call_args.kwargs["json"]["travelMode"]=="WALK" and post.call_args.kwargs["json"]["destination"]=={"placeId":"place-1"}
    assert route["provider"]=="google"


def test_missing_key_and_no_route():
    with pytest.raises(RouteUnavailable):google_request({},None)
    response=Mock();response.json.return_value={"routes":[]}
    with pytest.raises(RouteUnavailable):google_request({"action":"plan","origin":[78,17],"destination":[78.1,17]},"test-key",Mock(return_value=response))
