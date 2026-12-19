"""Offline Android HTTP tests with actual JPEG decoding and no AWS access."""
import base64
import hashlib
from io import BytesIO
import json
import os
import subprocess
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import connect_phone
from connect_phone import endpoint
from phone_server import Bench
from phone_api import dispatch, guide_entry, vision_entry
from scenarios import inputs

SCAN = "3" * 32
HEADERS = {"x-sarathi":"bench", "content-type":"application/json"}


def jpeg(rect=None, background="white"):
    im=Image.new("RGB",(512,384), background)
    if rect:
        ImageDraw.Draw(im).rectangle(rect,fill="black")
    dest=BytesIO()
    im.save(dest, "JPEG", quality=80)
    return base64.b64encode(dest.getvalue()).decode()


class Phone(unittest.TestCase):
    def setUp(self):
        self.bench=Bench()
        self.t=10000
        self.clock=patch("phone_server.clock",side_effect=lambda:self.t)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def post(self, path, **data):
        response=dispatch("POST", "/api/"+path, HEADERS, json.dumps(data), self.bench, None)
        self.assertEqual(response["statusCode"],200)
        return json.loads(response["body"])

    def photo(self, rect=None, reference=False, **overrides):
        args=dict(scan=SCAN,at_ms=self.t,image_b64=jpeg(rect,"#b6bcbc"),reference=reference)
        return self.post("vision", **{**args,**overrides})

    def read(self, columns=(2000,2000,2000,2000), timing="device"):
        packet,_=inputs(0,self.t,[2000]*4)
        packet["front"]["raw_mm"]=list(columns)*4
        packet.update(scan=SCAN,timing=timing)
        return self.post("guide",**packet)

    def test_left_visual_change_right_opening_and_ground_veto(self):
        self.assertEqual(self.photo(reference=True)["problem"],"reference_saved")
        self.t+=200
        result=self.photo((40,112,228,297))
        self.assertEqual(result["blocked"],[True,True,False,False])
        self.assertEqual(self.read()["turn_deg"],15)
        self.t+=200
        packet,_=inputs(0,self.t,[2000]*4,floor_mm=1400)
        packet.update(scan=SCAN,timing="device")
        self.assertEqual(self.post("guide",**packet)["reason"],"possible_drop")

    def test_camera_unknown_and_frame_loss(self):
        self.assertEqual(self.photo()["problem"],"need_reference")
        self.t+=250
        self.photo(reference=True)
        self.t+=250
        self.assertEqual(self.photo(image_b64=jpeg(background="black"))["problem"],"poor_image")
        self.assertEqual(self.read()["action"],"HOLD")
        self.t+=250
        self.assertEqual(self.photo(image_b64="bogus")["stored"],False)
        self.assertEqual(self.read()["action"],"HOLD")

    def test_orientation_and_arrival_only(self):
        self.photo(reference=True)
        self.t+=200
        self.photo()
        self.assertEqual(self.read((800,800,2000,2000))["turn_deg"],-15)
        self.t+=200
        self.assertEqual(self.read((800,800,2000,2000),"arrival")["action"],"HOLD")
        self.t+=200
        self.assertEqual(self.read((None,800,2000,2000))["reason"],"grid_unknown")
        self.t+=1000
        self.assertEqual(self.read()["reason"],"stale_vision")

    def test_path_recovery_http_preserves_pose_and_rejects_arrival_only(self):
        self.photo(reference=True)
        for _ in range(2):
            self.t += 300
            self.photo()
            packet, _ = inputs(0, self.t, [2200]*4)
            packet.update(scan=SCAN, timing="device", mode="corridor",
                          orientation_available=True, path_tracking=True,
                          path_pose=dict(valid=True, at_ms=self.t, x_m=1.2, y_m=2,
                                         reference_yaw=0, uncertainty_m=.1))
            result = self.post("guide", **packet)
        self.assertEqual(result["path"]["phase"], "rejoining")
        self.assertEqual(result["corridor"]["turn_deg"], -15)
        self.t += 300
        self.photo()
        packet, _ = inputs(0, self.t, [2200]*4)
        packet.update(scan=SCAN, timing="arrival", mode="corridor",
                      orientation_available=True, path_tracking=True,
                      path_pose=dict(valid=True, at_ms=self.t, x_m=1.2, y_m=2,
                                     reference_yaw=0, uncertainty_m=.1))
        self.assertEqual(self.post("guide", **packet)["reason"], "arrival_only")

    def test_duplicate_image_and_reference_isolation(self):
        self.photo(reference=True)
        self.assertFalse(self.photo()["stored"])
        self.t+=300
        self.assertEqual(self.photo(scan="a"*32)["problem"],"need_reference")
        self.assertIsNone(self.photo()["problem"])
        self.assertEqual(self.read()["reason"],"confirming")
        self.t+=200
        self.photo()
        self.assertEqual(self.read()["action"],"FORWARD")

    def test_arrival_packets_cannot_confirm_later_openings(self):
        self.photo(reference=True)
        self.t+=200
        self.photo()
        self.assertEqual(self.read(timing="arrival")["reason"],"arrival_only")
        self.t+=200
        self.photo()
        self.assertEqual(self.read()["reason"],"confirming")

    def test_corridor_phone_mode_never_releases_forward(self):
        self.photo(reference=True)
        self.t += 300
        self.photo((40, 112, 228, 297))
        for expected in ("corridor_confirming", "side_observed"):
            packet, _ = inputs(0, self.t, [2100, 2100, 850, 800])
            packet.update(scan=SCAN, timing="arrival", mode="corridor", orientation_available=True)
            result = self.post("guide", **packet)
            self.assertEqual(result["action"], "HOLD")
            self.assertEqual(result["reason"], expected)
            if expected == "side_observed":
                self.assertEqual(result["corridor"]["turn_deg"], 15)
                self.assertIsNone(result["turn_deg"])
            self.t += 350
            self.photo((40, 112, 228, 297))

    def test_stationary_turn_with_plain_text_and_incomplete_depth(self):
        self.photo(reference=True)
        self.t+=200
        self.photo((40,112,228,297))
        result=self.read((1900,1750,900,None),timing="arrival")
        self.assertEqual(result["action"], "HOLD")
        self.assertEqual(result["scan_turn_deg"], 15)
        self.assertEqual(result["expires_ms"], 0)
        self.t+=200
        self.assertEqual(self.read((None,None,900,None),timing="arrival")["scan_turn_deg"],15)
        self.t+=1201
        self.assertIsNone(self.read((1900,1750,900,None),timing="arrival")["scan_turn_deg"])

    def test_cannot_request_replay_or_send_arbitrary_fields(self):
        r=dispatch("POST","/api/guide",HEADERS,json.dumps(
            dict(scan=SCAN,at_ms=self.t,replay={"scene":"hall"})),self.bench,None)
        self.assertEqual(r["statusCode"],400)
        self.assertEqual(dispatch("POST","/api/guide",{},b"{}",self.bench,None)["statusCode"],403)

    def test_phone_routes(self):
        with patch.dict(os.environ, PHONE_TOKEN_HASH=hashlib.sha256(b"fixture").hexdigest()):
            e=dict(requestContext={"http":{"method":"GET"}},rawPath="/",headers={})
            self.assertIn("Connect ESP32",guide_entry(e,None)["body"])
            e.update(rawPath="/api/status",requestContext={"http":{"method":"POST"}},headers=HEADERS.copy())
            self.assertEqual(guide_entry(e,None)["statusCode"],401)
            e["headers"]["authorization"]="Bearer fixture"
            self.assertIn("AWS Rekognition",guide_entry(e,None)["body"])
            with patch.dict(os.environ, PHONE_EXPIRES_AT="10"), patch("service.clock", return_value=10000):
                self.assertEqual(guide_entry(e,None)["statusCode"],401)
            e.update(rawPath="/api/vision",body=json.dumps(dict(scan=SCAN,at_ms=self.t,image_b64="test")))
            self.assertEqual(guide_entry(e,None)["statusCode"],404)
            with patch("service.vision",return_value={"stored":True}) as cv:
                self.assertTrue(json.loads(vision_entry(e,None)["body"])["stored"])
                self.assertEqual(cv.call_args[0][0]["scan"],"phone_"+SCAN)

    def test_adb_private_wifi_only(self):
        self.assertEqual(endpoint("192.168.2.4:30000"),"192.168.2.4:30000")
        for wrong in ("localhost:12","1.1.1.1:5555","192.168.2.4:0","192.168.2.4"):
            with self.assertRaises(ValueError):
                endpoint(wrong)

    @patch("builtins.print")
    @patch("connect_phone.running", return_value=True)
    @patch("connect_phone.find_adb", return_value="adb")
    @patch("connect_phone.subprocess.run")
    def test_adb_pairs_then_cleans_up_only_its_own_forward(self, execute, *_):
        pair = "192.168.2.4:32006"
        phone = "192.168.2.4:31010"
        target = ["adb", "-s", phone]
        with patch("builtins.input", side_effect=[pair, phone, ""]):
            self.assertEqual(connect_phone.main(), 0)
        self.assertEqual([call.args[0] for call in execute.call_args_list], [
            ["adb", "pair", pair],
            ["adb", "connect", phone],
            target + ["get-state"],
            target + ["reverse", "--no-rebind", "tcp:8790", "tcp:8790"],
            target + ["reverse", "--remove", "tcp:8790"],
            ["adb", "disconnect", phone],
        ])
        execute.reset_mock()
        execute.side_effect = [None, None, subprocess.CalledProcessError(1, "reverse"), None]
        with patch("builtins.input", side_effect=["", phone]):
            with self.assertRaises(subprocess.CalledProcessError):
                connect_phone.main()
        self.assertEqual(execute.call_args.args[0], ["adb", "disconnect", phone])
        self.assertFalse(any("--remove" in call.args[0] for call in execute.call_args_list))


if __name__ == "__main__":
    unittest.main()
