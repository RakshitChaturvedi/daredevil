"""Google Maps Platform route provider for the local Sarathi demo."""
import math
import re
import requests
from gps_route import point, RouteUnavailable

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"


def decode_polyline(encoded):
    if not isinstance(encoded, str) or len(encoded) > 2_000_000:
        raise ValueError("Invalid route polyline")
    coordinates = []
    lat = lng = index = 0
    while index < len(encoded):
        values = []
        for _ in range(2):
            value = shift = 0
            while True:
                if index >= len(encoded) or shift > 30:
                    raise ValueError("Truncated route polyline")
                chunk = ord(encoded[index]) - 63
                index += 1
                if not 0 <= chunk <= 63:
                    raise ValueError("Invalid route polyline")
                value |= (chunk & 31) << shift
                shift += 5
                if chunk < 32:
                    break
            values.append(~(value >> 1) if value & 1 else value >> 1)
        lat += values[0]
        lng += values[1]
        coordinates.append(point([lng/100000, lat/100000]))
    return coordinates


def latlng(coordinates):
    return {"latitude": coordinates[1], "longitude": coordinates[0]}


def waypoint(coordinates):
    return {"location": {"latLng": latlng(coordinates)}}


def google_request(body, api_key, post=requests.post):
    if not api_key:
        raise RouteUnavailable("Google Maps is not configured. Add a Google Maps Platform API key with Places API (New) and Routes API enabled.")
    origin = point(body.get("origin"))
    action = body.get("action")
    headers = {"X-Goog-Api-Key": api_key, "Content-Type": "application/json"}
    if action == "search":
        destination = body.get("destination")
        if not isinstance(destination, str) or not 1 <= len(destination.strip()) <= 200:
            raise ValueError("Invalid destination")
        headers["X-Goog-FieldMask"] = "places.id,places.displayName,places.formattedAddress,places.location"
        data = post(PLACES_URL, headers=headers, json={
            "textQuery": destination.strip(), "pageSize": 5, "languageCode": "en",
            "locationBias": {"circle": {"center": latlng(origin), "radius": 20000}}
        }, timeout=12)
        data.raise_for_status()
        places = []
        for item in data.json().get("places", []):
            loc = item.get("location", {})
            name = item.get("displayName", {}).get("text")
            if not name or "latitude" not in loc or "longitude" not in loc:
                continue
            address = item.get("formattedAddress", "")
            label = name + (f", {address}" if address and address != name else "")
            places.append(dict(label=label, point=point([loc["longitude"], loc["latitude"]]), place_id=item.get("id")))
        return {"places": places[:3], "provider": "google"}
    if action != "plan":
        raise ValueError("Invalid routing action")
    destination = point(body.get("destination"))
    destination_waypoint = waypoint(destination)
    place_id = body.get("place_id")
    if isinstance(place_id, str) and 1 <= len(place_id) <= 512:
        destination_waypoint = {"placeId": place_id}
    headers["X-Goog-FieldMask"] = ("routes.duration,routes.distanceMeters,routes.legs.steps.polyline.encodedPolyline,"
                                  "routes.legs.steps.navigationInstruction.instructions,routes.legs.steps.navigationInstruction.maneuver")
    result = post(ROUTES_URL, headers=headers, json={"origin": waypoint(origin),
        "destination": destination_waypoint, "travelMode": "WALK", "polylineQuality": "HIGH_QUALITY",
        "polylineEncoding": "ENCODED_POLYLINE", "languageCode": "en-IN", "units": "METRIC"}, timeout=12)
    result.raise_for_status()
    routes = result.json().get("routes", [])
    if not routes:
        raise RouteUnavailable("No Google Maps walking route found.")
    route = routes[0]
    geometry, steps = [], []
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            vertices = decode_polyline(step.get("polyline", {}).get("encodedPolyline", ""))
            if not vertices:
                raise RouteUnavailable("Google Maps returned incomplete walking geometry.")
            start = len(geometry)
            if geometry:
                previous=geometry[-1];first=vertices[0]
                east=(first[0]-previous[0]+180)%360-180
                gap=111195*math.hypot(east*math.cos(math.radians(previous[1])),first[1]-previous[1])
                if gap>3:raise RouteUnavailable("Google Maps returned disconnected walking geometry.")
                if previous==first:
                    start-=1;vertices=vertices[1:]
            geometry.extend(vertices)
            instruction = step.get("navigationInstruction", {})
            steps.append(dict(index=start, instruction=instruction.get("instructions") or "Continue along the walking route", type=instruction.get("maneuver")))
    duration = route.get("duration", "")
    if len(geometry) < 2 or not steps or not re.fullmatch(r"\d+(?:\.\d+)?s", duration):
        raise RouteUnavailable("Google Maps returned an incomplete walking route.")
    steps.append(dict(index=len(geometry)-1, instruction="Arrive near destination", type="ARRIVE"))
    return dict(geometry=geometry, steps=steps, duration_s=float(duration[:-1]), destination=destination,
                provider="google", distance_m=route.get("distanceMeters"))
