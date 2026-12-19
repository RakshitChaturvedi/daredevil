"""Exercise both handlers in process with fake credentials, local DynamoDB and stubbed CV."""

import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import boto3
from botocore.stub import Stubber
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
import service
from phone_api import guide_entry, vision_entry
from scenarios import inputs


@mock_aws
@patch.dict(os.environ, STATE_TABLE="SarathiTest", AWS_DEFAULT_REGION="us-east-1")
class CloudTest(unittest.TestCase):
    def setUp(self):
        service.client.cache_clear()
        self.addCleanup(service.client.cache_clear)
        # Moto wraps the test methods, so initialize the table in each method.

    def setup_table(self):
        service.client("dynamodb").create_table(
            TableName="SarathiTest", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "scan", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "scan", "KeyType": "HASH"}])

    def publish(self, at, scan="simulation", fail=False):
        event = dict(scan=scan, at_ms=at, yaw_deg=0,
                     image_b64=base64.b64encode(b"image-stand-in").decode())
        with Stubber(service.client("rekognition")) as stub:
            if fail:
                stub.add_client_error("detect_labels", service_error_code="ThrottlingException")
            else:
                stub.add_response("detect_labels", {
                    "ImageProperties": {"Quality": {"Brightness": 65, "Sharpness": 90}},
                    "Labels": [{"Name": "Indoors", "Confidence": 96, "Instances": []}]
                }, {"Image": {"Bytes": b"image-stand-in"},
                    "Features": ["GENERAL_LABELS", "IMAGE_PROPERTIES"],
                    "MinConfidence": 50, "MaxLabels": 80})
            with patch.object(service, "clock", return_value=at+50):
                result = service.vision(event, None)
            stub.assert_no_pending_responses()
            return result

    def send(self, at, seq=None, delay=0, **changes):
        packet, _ = inputs(0, at, [2100]*4)
        packet.update(changes)
        if seq is not None:
            packet["floor"]["seq"] = seq
            packet["front"]["seq"] = seq+1
        with patch.object(service, "clock", side_effect=[at+30, at+30, at+30, at+30+delay]):
            return service.guide(packet, None)

    def test_handlers(self):
        self.setup_table()
        self.assertTrue(self.publish(9940)["stored"])
        self.assertEqual(self.send(10000)["reason"], "confirming")
        self.assertFalse(self.publish(9900)["stored"])
        self.assertTrue(self.publish(10340)["stored"])
        self.assertEqual(self.send(10400)["action"], "FORWARD")
        self.assertEqual(self.send(10400)["reason"], "out_of_order")
        self.assertEqual(self.send(10600, seq=10400)["reason"], "out_of_order")
        self.assertEqual(self.send(10600, scan="isolated")["reason"], "vision_unknown")
        self.assertTrue(self.publish(10740, fail=True)["stored"])
        self.assertEqual(self.send(10800)["reason"], "vision_unknown")

    def test_expired_on_return(self):
        self.setup_table()
        self.publish(9940)
        self.send(10000)
        self.publish(10340)
        self.assertEqual(self.send(10400, delay=551)["reason"], "expired")

    @patch.dict(os.environ, PHONE_TOKEN_HASH=hashlib.sha256(b"fixture").hexdigest())
    @patch.object(service, "clock", return_value=10100)
    def test_phone_camera_to_guide(self, _clock):
        self.setup_table()
        scan = "a"*32

        def post(handler, path, payload):
            req = dict(rawPath="/api/"+path, requestContext={"http": {"method": "POST"}},
                       headers={"Authorization": "Bearer fixture", "X-Sarathi": "bench",
                                "Content-Type": "application/json"},
                       body=json.dumps(dict(payload, scan=scan)))
            res = handler(req, None)
            self.assertEqual(res["statusCode"], 200)
            return json.loads(res["body"])

        box = dict(Left=.05, Width=.4, Top=.25, Height=.5)
        instance = dict(BoundingBox=box, Confidence=93)
        with Stubber(service.client("rekognition")) as stub:
            stub.add_response("detect_labels", {
                "ImageProperties": {"Quality": {"Brightness": 60, "Sharpness": 72}},
                "Labels": [dict(Name="Chair", Confidence=95, Instances=[instance])]
            })
            photo = post(vision_entry, "vision",
                         dict(at_ms=9900, image_b64=base64.b64encode(b"fixture").decode()))
            stub.assert_no_pending_responses()
        self.assertEqual(photo["blocked"], [True, True, False, False])
        self.assertEqual(photo["objects"][0]["bottom"], .75)
        packet, _ = inputs(0, 10000, [1900]*4)
        packet.update(timing="device")
        self.assertEqual(post(guide_entry, "guide", packet)["turn_deg"], 15)
        item = service.client("dynamodb").get_item(
            TableName="SarathiTest", Key={"scan": {"S": "phone_"+scan}})["Item"]
        self.assertEqual(set(item), {"scan", "camera", "cameraAt", "sweep", "sampleAt", "expires"})
        self.assertNotIn("image_b64", item["camera"]["S"])

    def test_write_conflict_holds(self):
        self.setup_table()
        self.publish(9940)
        self.send(10000)
        self.publish(10340)
        with patch.object(service.client("dynamodb"), "update_item", side_effect=RuntimeError):
            self.assertEqual(self.send(10400)["action"], "HOLD")

    def test_unlocated_camera_hazard_uses_depth_for_manual_scan(self):
        from engine import decide

        packet, camera = inputs(0, 10000, [650, 700, 1700, 1900])
        packet.update(manual_scan=True, arrival_only=True)
        camera.update(problem="unlocated_hazard", blocked=[False]*4)
        result, history = decide(packet, camera, [], 10020)
        self.assertEqual(result["action"], "HOLD")
        self.assertEqual(result["scan_turn_deg"], 15)
        self.assertEqual(result["camera_at_ms"], camera["at_ms"])
        self.assertEqual(history, [])
        camera["yaw_deg"] = 15
        self.assertIsNone(decide(packet, camera, [], 10020)[0]["scan_turn_deg"])
        camera["yaw_deg"] = 0
        packet["aligned"] = False
        self.assertIsNone(decide(packet, camera, [], 10020)[0]["scan_turn_deg"])


if __name__ == "__main__":
    unittest.main()
