"""Pedestrian routing, destination selection, and GPS progress for the voice agent."""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from typing import Literal

import asyncio
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, Field


MAX_ACCURACY_METERS = 40
MAX_FIX_AGE_SECONDS = 15


class NavigationRequest(BaseModel):
    action: Literal["start", "select", "next_turn", "where_am_i", "stop", "position", "gps_lost"]
    destination: str | None = Field(default=None, max_length=200)
    choice: int | None = Field(default=None, ge=1, le=3)
    selectionId: int | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    timestamp: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    def fix(self) -> tuple[float, float] | None:
        if None in (self.lat, self.lng, self.accuracy, self.timestamp):
            return None
        if self.accuracy > MAX_ACCURACY_METERS or not -5 <= time.time() - self.timestamp <= MAX_FIX_AGE_SECONDS:
            return None
        return self.lng, self.lat


Point = tuple[float, float]


@dataclass(frozen=True)
class Place:
    label: str
    point: Point


@dataclass(frozen=True)
class Step:
    instruction: str
    start: int


@dataclass(frozen=True)
class Route:
    geometry: list[Point]
    steps: list[Step]
    offsets: list[float]
    duration: float


class RoutingError(Exception):
    pass


def _xy(origin: Point, point: Point) -> Point:
    longitude_delta = (point[0] - origin[0] + 180) % 360 - 180
    return longitude_delta * 111_195 * math.cos(math.radians(origin[1])), (point[1] - origin[1]) * 111_195


def _distance(a: Point, b: Point) -> float:
    return math.hypot(*_xy(a, b))


def _point(raw: list[float]) -> Point:
    lng, lat = raw[:2]
    if not (-180 <= lng <= 180 and -90 <= lat <= 90):
        raise ValueError("Invalid provider coordinates")
    return lng, lat


class WalkingProvider:
    async def request(self, service, operation, **params):
        def call():
            client = boto3.client(service, region_name=os.environ.get("AWS_REGION", "ap-south-1"))
            return getattr(client, operation)(**params)
        try:
            return await asyncio.to_thread(call)
        except (BotoCoreError, ClientError) as exc:
            raise RoutingError("Amazon Location is unavailable. Try again shortly.") from exc

    async def reverse(self, point):
        data = await self.request("geo-places", "reverse_geocode", QueryPosition=list(point), MaxResults=1)
        return next((item.get("Address", {}).get("Label") or item.get("Title")
                     for item in data.get("ResultItems", [])), None)

    async def search(self, destination: str, focus: Point | None) -> list[Place]:
        params = {"QueryText": destination, "MaxResults": 5}
        if focus:
            params["BiasPosition"] = list(focus)
        else:
            params["Filter"] = {"BoundingBox": [68, 6, 98, 38], "IncludeCountries": ["IND"]}
        data = await self.request("geo-places", "search_text", **params)
        places = []
        try:
            for feature in data["ResultItems"]:
                label = (feature.get("Address", {}).get("Label") or feature["Title"]).strip()
                point = _point(feature["Position"])
                if label and not any(_distance(place.point, point) < 20 and place.label.casefold() == label.casefold() for place in places):
                    places.append(Place(label, point))
        except (KeyError, IndexError, AttributeError, TypeError, ValueError) as exc:
            raise RoutingError("The walking service returned an unreadable destination.") from exc
        return places[:3]

    async def route(self, origin: Point, destination: Place) -> Route:
        data = await self.request(
            "geo-routes", "calculate_routes", Origin=list(origin), Destination=list(destination.point),
            TravelMode="Pedestrian", LegGeometryFormat="Simple", TravelStepType="Default",
            Languages=["en"], LegAdditionalFeatures=["TravelStepInstructions", "Summary"])
        if not data.get("Routes"):
            raise RoutingError("No walking route was found from this location.")
        try:
            route = data["Routes"][0]
            geometry, steps = [], []
            for leg in route["Legs"]:
                base = len(geometry)
                geometry.extend(_point(raw) for raw in leg["Geometry"]["LineString"])
                steps.extend(Step(step["Instruction"], base + step["GeometryOffset"])
                             for step in leg["PedestrianLegDetails"]["TravelSteps"]
                             if step["Type"] != "Arrive")
            duration = sum(float(leg["PedestrianLegDetails"]["Summary"]["Overview"]["Duration"])
                           for leg in route["Legs"])
            if (len(geometry) < 2 or not steps or not math.isfinite(duration) or duration < 0
                    or any(not isinstance(step.instruction, str) or not step.instruction.strip()
                           or not isinstance(step.start, int) or not 0 <= step.start < len(geometry) for step in steps)
                    or any(a.start > b.start for a, b in zip(steps, steps[1:]))):
                raise ValueError("Invalid walking route")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingError("The walking service returned an unreadable route.") from exc
        offsets = [0.0]
        for a, b in zip(geometry, geometry[1:]):
            offsets.append(offsets[-1] + _distance(a, b))
        return Route(geometry, steps, offsets, duration)


class Navigation:
    def __init__(self, provider: WalkingProvider):
        self.provider = provider
        self.state = {}
        self.version = 0
        self.reset()

    def reset(self):
        self.version += 1
        self.places = []
        self.destination = None
        self.route = None
        self.progress = 0.0
        self.last_fix = 0.0
        self.off_route = 0
        self.last_reroute = -math.inf
        self.state.clear()
        self.state.update(active=False, destination=None, steps=[], stepIndex=0, etaMin=0,
                          status="idle", choices=[], selectionId=None)

    def result(self, spoken=""):
        return {"nav": self.state.copy(), "spoken": spoken}

    async def start(self, request: NavigationRequest):
        query = (request.destination or "").strip()
        if not query:
            return self.result("Where would you like to go?")
        self.reset()
        version = self.version
        try:
            places = await self.provider.search(query, request.fix())
        except RoutingError as error:
            return self.result(str(error) if version == self.version else "")
        if version != self.version:
            return self.result()
        if not places:
            return self.result("I could not find that destination. Try the street, neighborhood, or city.")
        self.places = places
        choices = [place.label for place in places]
        self.state.update(status="selecting", choices=choices, selectionId=version)
        if len(places) == 1 and request.fix():
            return await self.select(request, choice=1, version=version)
        options = ". ".join(f"{index}. {label}" for index, label in enumerate(choices, 1))
        return self.result(f"I found {options}. Say option one, two, or three, or choose on screen." if len(places) > 1
                           else f"I found {options}. Enable precise location, then say option one or choose on screen.")

    async def select(self, request: NavigationRequest, *, choice=None, version=None):
        choice = choice if choice is not None else request.choice
        version = version if version is not None else request.selectionId
        if not self.places or version != self.version:
            return self.result("Search for a destination first.")
        if not choice or choice > len(self.places):
            return self.result("Choose one of the listed destinations.")
        origin = request.fix()
        if origin is None:
            return self.result("Precise GPS is unavailable. Enable location and try selecting the destination again.")
        place = self.places[choice - 1]
        # Invalidate competing lookups without invalidating the visible selection on failure.
        self.version += 1
        version = self.version
        self.state.update(selectionId=version)
        return await self._load_route(origin, place, version, request.timestamp, rerouting=False)

    async def _load_route(self, origin, place, version, timestamp, *, rerouting):
        try:
            if _distance(origin, place.point) <= 15:
                if version == self.version:
                    return self._arrived(place.label)
                return self.result()
            route = await self.provider.route(origin, place)
        except RoutingError as error:
            if version != self.version:
                return self.result()
            if rerouting:
                self.state.update(status="off_route")
            return self.result(str(error))
        if version != self.version:
            return self.result()
        self.destination = place
        self.route = route
        self.progress = 0.0
        self.last_fix = max(self.last_fix, timestamp)
        self.off_route = 0
        self.places = []
        self.state.update(active=True, destination=place.label, steps=[step.instruction for step in route.steps],
                          stepIndex=0, etaMin=math.ceil(route.duration / 60), status="walking", choices=[], selectionId=None)
        prefix = "Walking route updated." if rerouting else f"Walking route to {place.label}, about {self.state['etaMin']} minutes."
        return self.result(f"{prefix} {self.instruction()}")

    def _arrived(self, label):
        self.reset()
        self.state.update(destination=label, status="arrived")
        return self.result(f"You are near your destination, {label}.")

    def instruction(self, *, upcoming=False):
        if not self.route:
            return "No active walking route."
        if self.state["status"] != "walking":
            return "Walking guidance is paused until your location is reliable again."
        index = self.state["stepIndex"]
        if upcoming and self.progress - self.route.offsets[self.route.steps[index].start] > 15:
            if index + 1 == len(self.route.steps):
                return "Continue along the walking route toward your destination."
            index += 1
        step = self.route.steps[index]
        meters = self.route.offsets[step.start] - self.progress
        if meters > 25:
            return f"In about {round(meters / 10) * 10} meters: {step.instruction}"
        return step.instruction

    def lost(self):
        if not self.route or self.state["status"] == "gps_lost":
            return self.result()
        self.version += 1
        self.off_route = 0
        self.state.update(status="gps_lost")
        return self.result("GPS is weak or unavailable. Walking guidance is paused.")

    async def position(self, request: NavigationRequest):
        if not self.route or self.state["status"] == "rerouting":
            return self.result()
        point = request.fix()
        if point is None:
            return self.lost()
        if request.timestamp <= self.last_fix:
            return self.result()
        self.last_fix = request.timestamp
        route = self.route
        # Look locally along the route to avoid jumping ahead at a loop or crossing.
        closest, along = math.inf, self.progress
        for index, (a, b) in enumerate(zip(route.geometry, route.geometry[1:])):
            start, end = route.offsets[index:index + 2]
            if end < self.progress - 30 or start > self.progress + 100 or end <= start:
                continue
            x, y = _xy(a, b)
            px, py = _xy(a, point)
            fraction = max(0, min(1, (px * x + py * y) / (x * x + y * y)))
            projected = start + (end - start) * fraction
            if not self.progress - 30 <= projected <= self.progress + 100:
                continue
            distance = math.hypot(px - fraction * x, py - fraction * y)
            if distance < closest:
                closest, along = distance, projected

        if closest > max(30, request.accuracy * 1.5):
            self.off_route += 1
            previous = self.state["status"]
            self.state.update(status="off_route")
            if self.off_route >= 2 and time.time() - self.last_reroute >= 15:
                self.last_reroute = time.time()
                self.state.update(status="rerouting")
                return await self._load_route(point, self.destination, self.version, request.timestamp, rerouting=True)
            return self.result("You may be off route. Checking your location." if previous == "walking" else "")

        self.off_route = 0
        resumed = self.state["status"] != "walking"
        self.state.update(status="walking")
        self.progress = max(self.progress, along)
        remaining = route.offsets[-1] - self.progress
        if remaining <= 20 and request.accuracy <= 20 and _distance(point, self.destination.point) <= 25:
            return self._arrived(self.destination.label)
        old_index = self.state["stepIndex"]
        # A step describes the maneuver at its first geometry point. Announce it on approach.
        index = old_index
        while index + 1 < len(route.steps) and route.offsets[route.steps[index + 1].start] <= self.progress + 25:
            index += 1
        fraction = remaining / route.offsets[-1] if route.offsets[-1] else 0
        self.state.update(stepIndex=index, etaMin=math.ceil(route.duration * fraction / 60))
        return self.result(self.instruction() if resumed or index != old_index else "")

    def stop(self):
        label = self.state["destination"]
        pending = bool(self.state["choices"])
        self.reset()
        return self.result(f"Stopped walking route to {label}." if label else
                           "Destination selection cancelled." if pending else "Navigation is off.")
