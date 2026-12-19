"""Single-owner phone deployment. API Gateway HTTP API v2 and Lambda."""
import base64
import copy
import hashlib
import hmac
import json
import os
import secrets
import time
import zlib
from dataclasses import asdict
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

import boto3
from mangum import Mangum

import server
from navigation import Navigation, Place, Route, Step, WalkingProvider


initial = copy.deepcopy(server.APP_STATE)
initial["cane"].update(connected=False, batteryPct=None, batteryV=None, mode="offline", motorSwitch=False)
headers = {"cache-control": "no-store", "referrer-policy": "no-referrer",
           "x-frame-options": "DENY", "x-content-type-options": "nosniff"}
login = """<!doctype html><html lang="en"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sarathi sign in</title><body style="background:#091625;color:white;font:1.3rem system-ui;padding:6vw">
<h1>Sarathi</h1><form method="post" action="/login">
<label>Private access code<br><input type="password" name="code" required style="font:inherit;width:90%"></label>
<p><button style="font:inherit;padding:.6em">Open Sarathi</button></p></form>
<script>if(location.hash.length>1){document.forms[0].elements.code.value=location.hash.slice(1);
history.replaceState(null,"","/");document.forms[0].submit()}</script></body></html>"""


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def signature(value):
    return hmac.new(os.environ["SESSION_KEY"].encode(), value.encode(), "sha256").hexdigest()


def session_id(event):
    jar = SimpleCookie()
    jar.load("; ".join(event.get("cookies", [])))
    if "__Host-sarathi" in jar:
        token = jar["__Host-sarathi"].value
        value, _, sig = token.rpartition(".")
        if token.isascii() and hmac.compare_digest(sig, signature(value)):
            expiry, sid = value.split(".")
            if int(expiry) > time.time():
                return sid
    return None


def pack():
    nav = server.navigation
    data = {k: v for k, v in vars(nav).items() if k != "provider"}
    if data["last_reroute"] == float("-inf"):
        data["last_reroute"] = None
    return zlib.compress(json.dumps([server.APP_STATE, data], default=asdict, allow_nan=False).encode())


def restore(blob):
    # Lambda runs one request at a time per execution environment.
    nav = server.navigation = Navigation(WalkingProvider())
    server.APP_STATE = copy.deepcopy(initial)
    if not blob:
        return
    server.APP_STATE, data = json.loads(zlib.decompress(blob))
    data["places"] = [Place(**item) for item in data["places"]]
    if data["destination"]:
        data["destination"] = Place(**data["destination"])
    route = data["route"]
    if route:
        route["steps"] = [Step(**step) for step in route["steps"]]
        data["route"] = Route(**route)
    if data["last_reroute"] is None:
        data["last_reroute"] = float("-inf")
    vars(nav).update(data)


def handler(event, context):
    path = event["rawPath"]
    method = event["requestContext"]["http"]["method"]
    if path == "/login" and method == "POST":
        body = event.get("body") or ""
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode(errors="replace")
        code = parse_qs(body[:256]).get("code", [""])[0]
        if hmac.compare_digest(digest(code), os.environ["ACCESS_HASH"]):
            value = f"{int(time.time()) + 604800}.{secrets.token_hex(16)}"
            cookie = f"__Host-sarathi={value}.{signature(value)}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=604800"
            return {"statusCode": 303, "headers": {**headers, "location": "/"}, "cookies": [cookie]}
        return {"statusCode": 403, "headers": headers, "body": "Invalid code. Go back and try again."}
    sid = session_id(event)
    if not sid:
        if path == "/" and method == "GET":
            return {"statusCode": 200, "headers": {**headers, "content-type": "text/html; charset=utf-8"}, "body": login}
        return {"statusCode": 401, "headers": headers, "body": "Sign in to Sarathi."}
    # Use the same decoded path as the ASGI adapter.
    path = event["requestContext"]["http"]["path"]
    if path not in ("/", "/static/pcm-vad-processor.js", "/api/config", "/api/chat", "/api/state",
                    "/api/stt", "/api/tts", "/api/nav", "/api/cane", "/api/sos"):
        return {"statusCode": 404, "headers": headers}
    if method == "POST" and event["headers"].get("sec-fetch-site", "same-origin") != "same-origin":
        return {"statusCode": 403, "headers": headers}
    stateful = path in ("/api/chat", "/api/state", "/api/nav", "/api/cane", "/api/sos")
    if stateful:
        db = boto3.client("dynamodb")
        table = os.environ["STATE_TABLE"]
        key = {"id": {"S": sid}}
        item = db.get_item(TableName=table, Key=key, ConsistentRead=True).get("Item", {})
        revision = item.get("revision", {"N": "0"})
        blob = item.get("data", {}).get("B") if int(item.get("expires", {}).get("N", 0)) > time.time() else None
        restore(blob)
    result = Mangum(server.app, lifespan="off")(event, context)
    result.setdefault("headers", {}).update(headers)
    if path in ("/api/nav", "/api/cane", "/api/sos") and result["statusCode"] == 200:
        try:
            db.put_item(TableName=table, Item={**key, "data": {"B": pack()},
                        "revision": {"N": str(int(revision["N"]) + 1)},
                        "expires": {"N": str(int(time.time()) + 86400)}},
                        ConditionExpression="attribute_not_exists(id) OR revision = :old",
                        ExpressionAttributeValues={":old": revision})
        except db.exceptions.ConditionalCheckFailedException:
            return {"statusCode": 409, "headers": headers, "body": "State changed. Please retry."}
    return result
