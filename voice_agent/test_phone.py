"""Offline HTTP API v2 request and persistence tests."""
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.append(str(Path(__file__).parent / "build" / "tools"))
pytest.importorskip("mangum")
import cloud
import server
from navigation import Place, Route, Step


@pytest.fixture
def phone(monkeypatch):
    monkeypatch.setenv("ACCESS_HASH", hashlib.sha256(b"test-code").hexdigest())
    monkeypatch.setenv("SESSION_KEY", "test")
    monkeypatch.setenv("STATE_TABLE", "test")
    monkeypatch.setenv("CANE_PROVIDER", "offline")
    monkeypatch.setattr(server, "navigation", server.navigation)
    monkeypatch.setattr(server, "APP_STATE", server.APP_STATE)
    items = {}

    class Database:
        def get_item(self, Key, **kwargs):
            return {"Item": items.get(Key["id"]["S"], {})}

        def put_item(self, Item, **kwargs):
            items[Item["id"]["S"]] = Item

    monkeypatch.setattr(cloud.boto3, "client", lambda service: Database())

    def send(path, cookie="", body=None):
        method = "POST" if body is not None else "GET"
        event = {"version": "2.0", "rawPath": path, "rawQueryString": "",
                 "requestContext": {"http": {"method": method, "path": path, "sourceIp": "127.0.0.1"}},
                 "headers": {"host": "example.org", "content-type": "application/json"},
                 "cookies": [cookie], "body": body, "isBase64Encoded": False}
        return cloud.handler(event, None)
    return send


def test_phone_auth(phone):
    assert phone("/")["statusCode"] == 200
    assert phone("/api/chat", body="{}")["statusCode"] == 401
    assert phone("/login", body="code=wrong")["statusCode"] == 403
    cookie = phone("/login", body="code=test-code")["cookies"][0].split(";")[0]
    assert phone("/api/state", cookie + "0")["statusCode"] == 401
    assert "Sarathi Voice Agent" in phone("/", cookie)["body"]
    assert phone("/static/pcm-vad-processor.js", cookie)["statusCode"] == 200
    assert phone("/api/config", cookie)["statusCode"] == 200


def test_isolated_sessions(phone):
    a, b = [phone("/login", body="code=test-code")["cookies"][0].split(";")[0] for _ in range(2)]
    def state(cookie):
        return json.loads(phone("/api/state", cookie)["body"])
    assert not state(a)["cane"]["connected"]
    assert phone("/api/sos", a, '{"action":"dispatch"}')["statusCode"] == 200
    assert not state(b)["sos"]["active"]
    assert state(a)["sos"]["active"]
    assert phone("/api/nav", a, '{"action":"stop"}')["statusCode"] == 200


def test_route_roundtrip(phone):
    cloud.restore(None)
    nav = server.navigation
    nav.destination = Place("Park", (1, 2))
    nav.route = Route([(0, 1), (1, 2)], [Step("Go", 0)], [0, 10], 25)
    cloud.restore(cloud.pack())
    assert server.navigation.destination.label == "Park"
    assert server.navigation.route.steps[0].instruction == "Go"
    assert server.navigation.last_reroute == float("-inf")
