"""Authenticated, stateless Amazon Location pedestrian route requests."""
from vision import number


class RouteUnavailable(Exception):
    pass


def point(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(map(number, value)) or not -180 <= value[0] <= 180
            or not -90 <= value[1] <= 90):
        raise ValueError("Invalid coordinates")
    return list(value)


def request_route(body, client, api_key=None):
    auth = {"Key": api_key} if api_key else {}
    origin = point(body.get("origin"))
    action = body.get("action")
    if action == "search":
        query = body.get("destination")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
            raise ValueError("Invalid destination")
        result = client("geo-places").search_text(QueryText=query.strip(), BiasPosition=origin, MaxResults=5, **auth)
        places = []
        for item in result.get("ResultItems", []):
            label = item.get("Address", {}).get("Label") or item.get("Title")
            if isinstance(label, str) and label.strip():
                places.append(dict(label=label.strip(), point=point(item["Position"])))
        return {"places": places[:3]}
    if action != "plan":
        raise ValueError("Invalid routing action")
    destination = point(body.get("destination"))
    result = client("geo-routes").calculate_routes(
        Origin=origin, Destination=destination, TravelMode="Pedestrian",
        TravelStepType="TurnByTurn", LegGeometryFormat="Simple", Languages=["en"],
        LegAdditionalFeatures=["TravelStepInstructions", "Summary"], **auth)
    if not result.get("Routes"):
        raise RouteUnavailable("No pedestrian route found.")
    geometry, steps, duration = [], [], 0
    for leg in result["Routes"][0]["Legs"]:
        if "PedestrianLegDetails" not in leg:
            raise RouteUnavailable("This route includes a non-walking leg.")
        base = len(geometry)
        vertices = [point(v) for v in leg["Geometry"]["LineString"]]
        if len(vertices) < 2:
            raise RouteUnavailable("Walking route has incomplete geometry.")
        geometry.extend(vertices)
        details = leg["PedestrianLegDetails"]
        duration += details["Summary"]["Overview"]["Duration"]
        for step in details["TravelSteps"]:
            offset, instruction = step.get("GeometryOffset"), step.get("Instruction")
            if (type(offset) is not int or not 0 <= offset < len(vertices)
                    or not isinstance(instruction, str) or not instruction.strip()):
                raise RouteUnavailable("Walking route has incomplete instructions.")
            steps.append(dict(index=base+offset, instruction=instruction, type=step.get("Type")))
    if len(geometry) < 2 or not steps or not number(duration) or duration < 0:
        raise RouteUnavailable("Walking route is incomplete.")
    if any(a["index"] > b["index"] for a, b in zip(steps, steps[1:])):
        raise RouteUnavailable("Walking route has unordered instructions.")
    return dict(geometry=geometry, steps=steps, duration_s=duration, destination=destination)
