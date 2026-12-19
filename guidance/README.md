# Indoor guidance demo

Sarathi estimates an opening using the front VL53L5CX grid, downward VL53L0X range and a phone camera mounted on the cane. The user supplies forward motion. The demo computes where the cane would point and when it should withhold a forward cue. It never commands a wheel. Use the simulator or a stationary test stand only.

**Testing the mounted phone?** Follow the [Android USB-C camera bench guide](PHONE.md). It includes a laptop-only JPEG test, live camera and ESP32 setup, expected results with the current board, and the optional AWS phone deployment.

## Run locally

From the Sarathi repository root with Python 3.11 or newer, run these commands separately.

```powershell
python -B guidance/demo.py --benchmark
python -B guidance/test_guidance.py
python -B guidance/demo.py --port 5175
```

Open [the viewer](http://127.0.0.1:5175/). Local replay needs no credentials, hardware, images, third-party libraries or cloud calls. It runs the same decision function as the cloud handler with synthetic depth, floor and camera results. The camera drawing illustrates a detection. Real image recognition runs only in the deployed vision handler.

Try these scenes in sequence.

| Scene | What to watch |
|---|---|
| Open hallway | Two aligned views confirm the forward cue. |
| Chair on the left | Depth alone looks open. A camera box vetoes two columns. Set the bearing to 359° and observe the 15° right turn to 14°. |
| Box on the right | A short depth reading redirects the cue to the left, even without a camera detection. |
| Both paths blocked | Camera and depth together rule out every opening. |
| Opening behind | Six views from a stationary pivot identify a candidate 120° left. Only a new facing view can confirm forward travel. |
| Floor drops away, raised threshold | A change of at least 150 mm in either direction cancels all direction cues. |
| Dark camera, camera delayed | Poor or expired visual evidence produces HOLD. |

The bearing slider rotates the whole simulation. Each result is a replay snapshot with synthetic timestamps. Decision timing measures the final call to `decide`. Replay timing includes scenario generation and, in Lambda mode, the signed invocation. Neither measures live camera-to-cue latency.

## How the engine decides

- A single view covers a **simulated 60°**. Four 15° columns yield three overlapping two-column windows centred at −15°, 0° and +15°. Measure the actual horizontal field of view, image crop, mounting offsets, column order and floor baseline before interpreting hardware data. Angular resolution and accuracy are different.
- Each column uses its nearest valid depth. A localized camera object vetoes each column its box touches. A box supplies no metric range. Known hazards without boxes and unusable images invalidate the view. The two central columns must each reach 1,500 mm for forward consideration. A return under 350 mm anywhere or an invalid range cancels the cue.
- **FORWARD** requires two consecutive aligned observations with different images. Subsequent faster sensor packets recheck every hazard even when the latest confirmed image is still valid. **POINT** chooses a visible side opening first, then a recently observed direction from the same stationary sweep. Prefer shorter turns, then more clearance. **HOLD** gives no bearing. A new scan starts after any translation, remount or sensor reboot.
- The sensor budget is 550 ms with at most 150 ms between the paired device reads. The camera budget is 1,200 ms. The yaw difference must be at most 4°. An old view can suggest a rescan for up to eight seconds. No unseen sector is marked clear. These are demo parameters.
- The direction uses a clockwise session reference from 0° to below 360°. Signed turns lie in [−180°, 180°). Positive is right. Yaw is orientation metadata for the mounted camera. The viewer simulates it. A single photo cannot provide an absolute compass heading.

## Cloud design

The phone supplies images and paired readings. The phone bench uses a fixed orientation of 0° and timestamps incoming USB data at receipt. Device ticks check pairing and order when available. The replay viewer simulates orientation changes. In the deployed design, AWS runs image inference and path decisions.

1. The vision Lambda sends image bytes to [Amazon Rekognition DetectLabels](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_DetectLabels.html) for object boxes and image quality. It projects boxes onto the depth grid and conditionally replaces the scan's last vision summary in DynamoDB. A delayed response cannot overwrite a newer camera result. The application stores no raw image in the table.
2. The guide Lambda reads the latest summary and sweep with a consistent DynamoDB read. It computes the cue without waiting on image inference, then conditionally writes the new sweep. Concurrent changes, expired responses and service errors produce HOLD. DynamoDB expiry is housekeeping. Timestamps enforce freshness.
3. By default both functions require [signed Lambda requests](https://docs.aws.amazon.com/lambda/latest/api/API_Invoke.html). Only the vision role can request image analysis. Supplying a nonempty `PhoneTokenHash` enables an optional HTTPS endpoint through API Gateway. The page is public and the functions authenticate the phone's API requests. See [phone deployment](PHONE.md#optional-aws-phone-deployment) before enabling it.

AWS supplies the trained detector, separate inference and decision workers, and shared conditional state across invocations. This avoids training and hosting a detector on the cane. Real network delay, detection accuracy and usable cue rate still need measurement. Maps, destination routing and autonomous movement are outside this demo.

## Packet contract

Use a unique `scan` per stationary pivot. The caller supplies a common synchronized clock in Unix milliseconds for both streams. Preserve the original acquisition time even after retries. Use `src/scenarios.py` for complete synthetic sensor examples.

- **VisionFunction** accepts `scan`, `at_ms`, `yaw_deg` and `image_b64`, an upright, aligned JPEG or PNG of up to 2,000,000 decoded bytes. Send a new view independently of sensor calls. Ignore a failed upload and withhold any cue until a fresh image is accepted.
- **GuideFunction** accepts `scan`, `at_ms` for the older sensor acquisition, `yaw_deg`, `baseline_mm`, `aligned` and the original `floor` and `front` schema 2 records from [the observation firmware](../engine/src/main.cpp). Pair floor then grid from one device boot, retaining `session`, `seq`, `tick_ms`, `kind`, `schema`, `raw_mm`, floor `timeout`, grid `shape` and `order`. Set `aligned` only for a verified mount and orientation.
- Read `action`, `reason`, `bearing_deg`, `turn_deg`, `lanes_mm` and `expires_ms`. Discard late, missing or superseded replies. Never connect the synthetic replay endpoint to actuators. A static sweep cannot account for moving people, phone drift or changes in position. Two depth columns cannot establish body clearance, and one downward beam cannot verify the entire floor. Walking and collision avoidance have not been validated.

## Offline integration checks

```powershell
python -m venv guidance/.venv
.\guidance\.venv\Scripts\python.exe -m pip install -r guidance/requirements-dev.txt
.\guidance\.venv\Scripts\python.exe -B -m unittest discover -s guidance -v
node --test guidance/test_usb.cjs
.\guidance\.venv\Scripts\cfn-lint.exe -i W3002 -t guidance/template.yaml
```

Use Node 22 or newer for the USB tests. The cloud tests use Moto for DynamoDB and Botocore Stubber for the image response. W3002 is expected for local Lambda source paths until packaging.

## Optional AWS deployment

Deployment incurs AWS usage and requires a configured AWS CLI, a private artifact bucket and an AWS region supporting Rekognition. From `guidance`, set `$env:ARTIFACT_BUCKET` to the bucket in that region. The [CloudFormation package step](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-cli-package.html) uploads only the Lambda source directory.

```powershell
aws cloudformation package --template-file template.yaml --s3-bucket $env:ARTIFACT_BUCKET --s3-prefix sarathi-guidance --output-template-file packaged.yaml
aws cloudformation deploy --template-file packaged.yaml --stack-name sarathi-guidance --capabilities CAPABILITY_IAM
$guide = aws cloudformation describe-stacks --stack-name sarathi-guidance --query "Stacks[0].Outputs[?OutputKey=='GuideFunction'].OutputValue" --output text
.\.venv\Scripts\python.exe -B demo.py --function $guide --port 5175
```

Stop any existing local viewer first. The optional viewer calls the deployed guide with a `replay` event. It still uses synthetic inputs and bypasses DynamoDB and Rekognition. Only separate vision and sensor packets exercise the full cloud path. Keep AWS credentials off the phone.
