import sys
import json
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from engine import decide
from gps_route import request_route, RouteUnavailable
from phone_api import dispatch
from scenarios import inputs
from vision import summarize


def fixture_provider():
    places = Mock()
    places.search_text.return_value = {"ResultItems": [{"Title": "Park", "Position": [78.1, 17.1]}]}
    routes = Mock()
    routes.calculate_routes.return_value = {"Routes": [{"Legs": [{
        "Geometry": {"LineString": [[78, 17], [78.1, 17], [78.1, 17.1]]},
        "PedestrianLegDetails": {"Summary": {"Overview": {"Duration": 150}}, "TravelSteps": [
            {"Type": "Depart", "GeometryOffset": 0, "Instruction": "Head east"},
            {"Type": "Turn", "GeometryOffset": 1, "Instruction": "Turn left"},
            {"Type": "Arrive", "GeometryOffset": 2, "Instruction": "Arrive"},
        ]},
    }]}]}
    return places, routes


def test_authenticated_routing_contract_and_pedestrian_provider():
    places, routes = fixture_provider()
    provider = {"geo-places": places, "geo-routes": routes}.__getitem__
    headers = {"x-sarathi": "bench", "content-type": "application/json"}
    with patch("phone_api.service.routing_client", provider):
        def call(body):
            result = dispatch("POST", "/api/route", headers, json.dumps(body), None, None)
            assert result["statusCode"] == 200
            return json.loads(result["body"])
        found = call(dict(action="search", origin=[78,17], destination="Park"))
        assert found["places"][0]["point"] == [78.1,17.1]
        route = call(dict(action="plan", origin=[78,17], destination=found["places"][0]["point"]))
        assert route["geometry"][-1] == found["places"][0]["point"]
        assert route["steps"][1]["instruction"] == "Turn left"
    assert routes.calculate_routes.call_args.kwargs["TravelMode"] == "Pedestrian"
    assert routes.calculate_routes.call_args.kwargs["LegGeometryFormat"] == "Simple"
    assert dispatch("POST", "/api/route", headers, "{}", None, "not-authorized")["statusCode"] == 401


def test_missing_walking_route_and_invalid_coordinates():
    _, routes = fixture_provider()
    routes.calculate_routes.return_value = {"Routes": []}
    try:
        request_route(dict(action="plan", origin=[78,17], destination=[78.1,17.1]), lambda _: routes)
    except RouteUnavailable:
        pass
    else:
        raise AssertionError("No route must not produce a usable path")
    try:
        request_route(dict(action="plan", origin=[180,91], destination=[78.1,17.1]), lambda _: routes)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid location accepted")


def packet(at, yaw=90, columns=(2300,2300,2300,2300), local_x=None, floor=1100, crossing=False, stale=False, object_name=None):
    sample, camera = inputs(yaw, at, columns, floor_mm=floor, object_name=object_name)
    sample.update(corridor=True, gps_tracking=True, orientation_available=True,
                  gps_goal=dict(bearing=90, reference_yaw=90, cross_track_m=0,
                                accuracy_m=5, remaining_m=100, progress_m=20, crossing=crossing,
                                at_ms=at-13000 if stale else at))
    if local_x is not None:
        sample.update(path_tracking=True, path_pose=dict(valid=True, at_ms=at, x_m=local_x, y_m=3,
                                                         reference_yaw=90, uncertainty_m=.1))
    return sample, camera


def confirmed(at, **kwargs):
    sample, camera = packet(at, **kwargs)
    _, history = decide(sample, camera, [], at+10)
    sample, camera = packet(at+300, **kwargs)
    return decide(sample, camera, history, at+310)[0]


def test_gps_route_with_camera_and_sensor_detour_then_rejoin():
    result = confirmed(10000)
    assert result["path"]["source"] == "gps" and result["path"]["phase"] == "following"
    assert result["corridor"]["turn_deg"] == 0
    # The CV label vetoes the left opening; forward depth also detects the chair.
    detected = confirmed(11000, columns=(850,850,2300,2300), object_name="Chair")
    assert detected["path"]["phase"] == "detour"
    assert detected["corridor"]["turn_deg"] == 15
    # GPS position stays on the road-scale line while local pose detects the detour.
    rejoining = confirmed(20000, local_x=1.2)
    assert rejoining["path"]["source"] == "local_detour"
    assert rejoining["corridor"]["turn_deg"] == -15
    assert rejoining["path"]["phase"] == "rejoining"
    passing = confirmed(22000, local_x=1.2, columns=(650,2300,2300,2300))
    assert passing["path"]["phase"] == "passing_obstacle"
    recovered = confirmed(24000, local_x=.1)
    assert recovered["path"]["phase"] == "following"
    assert recovered["corridor"]["turn_deg"] == 0


def test_gps_turn_requires_visible_opening_and_gps_floor_camera_veto():
    # GPS wants east, device faces north; a visible turn is issued in small increments.
    turned = confirmed(10000, yaw=0)
    assert turned["corridor"]["turn_deg"] == 15
    for options, reason in ((dict(stale=True), "gps_tracking_unknown"),
                            (dict(crossing=True), "crossing_requires_confirmation"),
                            (dict(floor=1400), "possible_drop")):
        result = confirmed(11000, **options)
        assert result["reason"] == reason and "corridor" not in result
    sample, _ = packet(12000)
    camera = summarize({"Labels": [{"Name":"Traffic Light", "Confidence":95}],
                        "ImageProperties":{"Quality":{"Brightness":60,"Sharpness":70}}},12000,90)
    result,_ = decide(sample,camera,[],12010)
    assert result["reason"] == "crossing_requires_confirmation" and "corridor" not in result

def test_amazon_location_restricted_api_key_forwarded_to_both_services():
    places, routes = fixture_provider()
    from gps_route import request_route
    provider={"geo-places":places,"geo-routes":routes}.__getitem__
    request_route(dict(action="search",origin=[78,17],destination="Park"),provider,"test-key")
    request_route(dict(action="plan",origin=[78,17],destination=[78.1,17.1]),provider,"test-key")
    assert places.search_text.call_args.kwargs["Key"]=="test-key"
    assert routes.calculate_routes.call_args.kwargs["Key"]=="test-key"
