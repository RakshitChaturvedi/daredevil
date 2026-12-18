"""Local navigation checks with scripted GPS and an Amazon Location fixture."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from test_aws import server
import navigation


@pytest.fixture
def walking(monkeypatch):
    client = TestClient(server.app)
    requests = []
    async def handle(self, service, operation, **params):
        requests.append(params)
        if operation == "search_text":
            query = params["QueryText"]
            places = [] if query == "unknown" else [{"Title": "Central Station, City A", "Position": [0.003, 0]}]
            if query == "Central Station":
                places.append({"Title": "Central Station, City B", "Position": [0.006, 0]})
            return {"ResultItems": places}
        assert service == "geo-routes" and operation == "calculate_routes"
        assert params["TravelMode"] == "Pedestrian"
        return {"Routes": [{"Legs": [{
            "Geometry": {"LineString": [params["Origin"], [0.001, 0], [0.002, 0], params["Destination"]]},
            "PedestrianLegDetails": {"Summary": {"Overview": {"Duration": 230}}, "TravelSteps": [
                {"Instruction": "Head east", "GeometryOffset": 0, "Type": "Depart"},
                {"Instruction": "Turn left onto Market Street", "GeometryOffset": 1, "Type": "Turn"},
                {"Instruction": "Continue on Market Street", "GeometryOffset": 2, "Type": "Continue"},
                {"Instruction": "Arrive", "GeometryOffset": 3, "Type": "Arrive"},
            ]},
        }]}]}

    monkeypatch.setattr(navigation.WalkingProvider, "request", handle)
    monkeypatch.setattr(server, "navigation", navigation.Navigation(navigation.WalkingProvider()))
    clock = time.time() - 10

    def send(action, *, lng=None, lat=0, accuracy=8, timestamp=None, **body):
        nonlocal clock
        clock += 0.1
        if lng is not None:
            body.update(lng=lng, lat=lat, accuracy=accuracy, timestamp=timestamp or clock)
        response = client.post("/api/nav", json={"action": action, **body})
        assert response.status_code == 200, response.text
        return response.json()

    return send, requests


def test_ambiguous_destination_confirmation_and_walking_payload(walking):
    send, requests = walking
    assert "could not find" in send("start", destination="unknown")["spoken"]
    options = send("start", destination="Central Station", lng=0)["nav"]
    assert len(options["choices"]) == 2 and not options["active"]
    assert requests[-1]["BiasPosition"] == [0, 0]
    assert "listed" in send("select", choice=3, selectionId=options["selectionId"])["spoken"]
    assert "GPS" in send("select", choice=1, selectionId=options["selectionId"], lng=0, accuracy=60)["spoken"]
    route = send("select", choice=2, selectionId=options["selectionId"], lng=0)["nav"]
    assert route["active"] and route["etaMin"] == 4
    assert route["destination"] == "Central Station, City B"
    assert [requests[-1]["Origin"], requests[-1]["Destination"]] == [[0, 0], [0.006, 0]]
    assert send("next_turn")["nav"]["stepIndex"] == 0


def test_route_walk_missed_turn_recovers_then_arrives(walking):
    send, requests = walking
    assert send("start", destination="Station, City A", lng=0)["nav"]["active"]
    assert "Turn left" in send("position", lng=0.00085)["spoken"]
    assert "off route" in send("position", lng=0.001, lat=0.0006)["spoken"]
    assert "route updated" in send("position", lng=0.001, lat=0.00065)["spoken"]
    assert requests[-1]["Origin"] == [0.001, 0.00065]
    assert send("position", lng=0.001)["nav"]["active"]
    assert send("position", lng=0.0018)["nav"]["active"]
    assert send("position", lng=0.0025)["nav"]["active"]
    arrival = send("position", lng=0.00295)
    assert arrival["nav"]["status"] == "arrived" and not arrival["nav"]["active"]
    assert "near your destination" in arrival["spoken"]


def test_stale_weak_and_out_of_order_gps_and_stop(walking):
    send, _ = walking
    send("start", destination="Station, City A", lng=0)
    assert send("position", lng=0.0003, accuracy=70)["nav"]["status"] == "gps_lost"
    assert send("position", lng=0.0004)["nav"]["status"] == "walking"
    assert not send("position", lng=0.0006, timestamp=time.time() - 11)["spoken"]
    assert send("position", lng=0.001, timestamp=time.time() - 20)["nav"]["status"] == "gps_lost"
    assert "paused" in send("next_turn")["spoken"]
    assert not send("stop")["nav"]["active"]
    assert not send("position", lng=0.001)["nav"]["active"]


def test_routing_service_disconnect_pauses_and_back_on_route_resumes(walking, monkeypatch):
    send, _ = walking
    send("start", destination="Station, City A", lng=0)

    async def unavailable(origin, destination):
        raise navigation.RoutingError("The walking service is unavailable.")

    monkeypatch.setattr(server.navigation.provider, "route", unavailable)
    send("position", lng=0.0006, lat=0.0007)
    paused = send("position", lng=0.0007, lat=0.0007)
    assert paused["nav"]["status"] == "off_route"
    assert "unavailable" in paused["spoken"]
    assert "paused" in send("next_turn")["spoken"]
    assert send("position", lng=0.0008)["nav"]["status"] == "walking"


def test_orientation_permission_failure_address_and_coordinate_fallback(walking, monkeypatch):
    send, _ = walking
    monkeypatch.setenv("NAV_REVERSE_GEOCODE", "1")
    assert "permission" in send("where_am_i")["spoken"]
    lookup = "Market Street"

    async def geocode(lat, lng):
        assert (lat, lng) == (12.97, 77.59)
        return lookup

    monkeypatch.setattr(server, "_reverse_geocode", geocode)
    assert "Market Street" in send("where_am_i", lng=77.59, lat=12.97)["spoken"]
    lookup = None
    assert "12.9700, 77.5900" in send("where_am_i", lng=77.59, lat=12.97)["spoken"]


def test_stop_invalidates_in_flight_route():
    async def check():
        requested = asyncio.Event()
        release = asyncio.Event()

        class SlowProvider:
            async def search(self, query, focus):
                return [navigation.Place(query, (0.003, 0))]

            async def route(self, origin, destination):
                requested.set()
                await release.wait()
                return navigation.Route([origin, destination.point], [navigation.Step("Head east", 0)], [0, 300], 210)

        service = navigation.Navigation(SlowProvider())
        request = navigation.NavigationRequest(action="start", destination="Station", lat=0, lng=0,
                                               accuracy=8, timestamp=time.time())
        task = asyncio.create_task(service.start(request))
        await requested.wait()
        service.stop()
        release.set()
        assert not (await task)["nav"]["active"]

    asyncio.run(check())
