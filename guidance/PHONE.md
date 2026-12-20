# Android USB-C camera bench

Use a **stationary stand with the motor battery disconnected**. Keep the board's USB supply separate from the motor battery. Do not walk with the test rig or use the results as mobility advice. There is no wheel command in the phone path.

The phone hosts the ESP32-S3 over USB and captures the rear camera. On the local bench, Wi-Fi carries the phone's requests through a private Android Debug Bridge (ADB) tunnel to a laptop. The laptop runs the image comparison and decision logic. On AWS, the same page can call a hosted API over HTTPS without the laptop or ADB.

## 1. Check the laptop first

On this PC, open [the camera bench](http://127.0.0.1:8790/) if the server is already running. Choose **Try box test**. Two generated JPEGs go through the local detector. Look for four highlighted cells on the left, **Blocked / Blocked / No veto / No veto**, and **Hold**. This test uses no camera or USB data. Choose **Stop all** to clear it.

On a fresh Windows installation, use Python 3.11 or newer and run from the repository root.

```powershell
python -m venv guidance/.venv
.\guidance\.venv\Scripts\python.exe -m pip install "Pillow>=11,<14"
.\guidance\.venv\Scripts\python.exe -B guidance/phone_server.py --port 8790
```

The server binds only to 127.0.0.1. Use Ctrl+C to stop a manually started server. The phone launcher can also start it automatically. Do not expose the port to the LAN.

## 2. Give the phone access to the laptop

1. Use an Android 11+ phone with USB host support and current Chrome. Connect both devices to the same trusted private Wi-Fi. Keep the USB-C port free for the board.
2. If ADB is missing, download [Google SDK Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools), review the terms and extract the ZIP into Downloads. Check that `%USERPROFILE%\Downloads\platform-tools\adb.exe` exists. The launcher also checks PATH and the standard Android SDK location. Android Studio is optional.
3. Enable Developer options by tapping **Build number** seven times in the phone's About settings if needed. In Developer options, enable [Wireless debugging](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi) and choose **Pair device with pairing code**.
4. On Windows, double-click [connect_phone.cmd](connect_phone.cmd). Type the pairing screen's **IP address and port**, then enter the pairing code in that terminal only. For a previously paired computer, press Enter at the first prompt.
5. Return to the main Wireless debugging screen. Type that screen's **IP address and port** into the launcher. The connection port generally differs from the pairing port. Leave the terminal open.
6. When the launcher says to open the page, visit **http://127.0.0.1:8790/** in Android Chrome. Check that the page says **Local comparison**. Before the tunnel is active, that address points only to the phone.

The launcher forwards one loopback port with `adb reverse`. No laptop firewall exception or public tunnel is needed. Use only your own trusted computer because wireless debugging grants device access. If pairing fails, recheck both ports and avoid a guest network that isolates devices.

## 3. Connect the cane and check the floor

1. Keep the motor battery disconnected. Close any laptop sensor viewer or serial monitor and unplug the ESP32 from the PC. Use a USB-C **data** cable, or a USB host/OTG adapter and data cable, from the phone to the board's [native USB Serial/JTAG port](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/usb-serial-jtag-console.html). Use the same board port used for the laptop captures.
2. Tap **Connect ESP32** and select the Espressif device. Approve the Android USB prompt. [Chrome WebUSB](https://developer.chrome.com/docs/capabilities/usb) must be able to claim the CDC serial interfaces of device `303a:1001`. If no device appears, check USB host support, cable, port, and any competing serial app. Leave power off if detection fails.
3. Wait for **Receiving**. If the known plain-text bench firmware is silent, confirm the battery checkbox and tap **Initialize sensors** once. The page sends `?` and waits for `IO4=0 IO5=0 running=0` before sending `i`. Do not initialize unknown firmware. Schema 2 streams on boot and needs no initialization.
4. Stand the cane still over level floor in its test position. Choose **Measure flat floor**. The median of 15 consecutive readings is used if their spread is at most 60 mm. A missing return or a change of at least 150 mm from the baseline prevents guidance. The downward distance is along its beam.
5. The grid uses centimetres as seen from behind the handle. It rotates serial order 180° once. A dash means unknown. Use a tall card reaching above the 60 cm forward sensor to check the left, centre and right as described below. Leave the alignment box unchecked if the two views disagree.

## 4. Test the camera and the 30 cm box

Camera testing also works by itself. Without complete sensor inputs the top of the page stays on **Hold**.

1. Secure the phone facing forward. Use **Open camera** and allow rear-camera access. Check that the preview includes the test area, especially the floor 30 cm ahead. The page uses a centred 512 × 384 crop. Preview alone does not send frames.
2. Remove the box and card. With even lighting and no bystanders, check the permission to send snapshots to the laptop. Tap **Set empty view**, wait for **reference saved**, then tap **Start analysis**. Keep the phone still.
3. Place the tall card about 80 cm away on your left as seen from the handle. Move your hand out of view. Check that orange image cells and shorter grid ranges appear on the same side. Repeat on your right and in the centre. Only confirm alignment after verifying the column boundaries. Remove the card.
4. Put the 30 cm tall box 30 cm in front, first on the left, then the right, then across the centre. Keep the phone and cane fixed. Record the camera columns, number of valid grid cells, floor distance and hold reason for each position. **No veto** only means the detector found no qualifying change. It does not establish an open path.
5. If the box is outside the crop, adjust the fixed mount, recheck alignment and recapture the empty view. At a 60 cm sensor height the top of a 30 cm box 30 cm ahead is about 45° below horizontal. The actual sensor tilt and phone height matter. Do not assume both can see the box.
6. Choose **Stop all** before unplugging. Press Enter in the launcher to remove its forward and disconnect. Disable Wireless debugging and forget the paired computer if no longer needed. Stop any server you started separately.

For a manual turn test, tap **Enable voice** and listen for the confirmation. With the alignment verified and the floor calibrated, try a chair slightly to the left about one metre ahead. A current camera detection and a nearby depth return in the same column can prompt a 15° scan. The engine prefers the side with fewer camera obstructions, then the farther observed edge. Turn the cane in place on the stand. The main status can remain **Hold** during this prompt. The forward grid shows its measured update rate independently of camera processing.

### How to read a hold

- The local detector compares a small reference image against new JPEGs on the laptop. Shadows, exposure changes, a moving camera or an object already in the reference can invalidate this test. A large change requires a new empty view. The application writes no camera files. The reference is held in laptop memory, with up to eight scans and inactive entries evicted on the next request after two minutes. Stop the server to clear memory immediately.
- The current plain-text stream has USB receipt times only. Direction stays disabled. Schema 2 adds boot identity, ordering and device ticks for pairing. USB buffering can still affect freshness. The phone uses a single stationary heading and cannot measure a 360° sweep.
- An incomplete 4 × 4 grid, very close return, bad floor, failed calibration, expired frame or missing connection blocks a cue. Camera evidence can veto a column. It cannot supply missing depth. The dashboard displays observations only. Use the [replay viewer](README.md) to exercise simulated openings.

## Corridor observation mode

Open the deployed page with `?mode=corridor` before any access-token fragment. Keep motor power disconnected and use a sighted observer in a clear, level corridor. Connect while stationary and verify the saved floor baseline, forward-grid orientation, camera view and **Phone orientation active**. Begin with the corridor ahead, then rotate the cane in place. A sighted observer can reposition the cane between stops to collect another view.

The display reports **Opening detected ahead**, **Inspect left**, **Inspect right**, or **Hold**. It checks both adjacent depth columns and their camera vetoes, and requires agreement across separate camera frames. The starting clear heading can be reused for a small heading correction. The phone tracks completed turns. It cannot measure sideways position or establish a safe walking route. A demonstrated opening is an observation only. Keep using a conventional mobility aid.

Test the empty corridor first. Then place a visible chair on the left, on the right and across the centre. Pause between placements and step out of the camera view. Unknown depth in a candidate lane, stale camera frames, an uncertain floor and camera tilt can produce **Hold**. Record the display and any turn readings before moving the test rig.

The motor preview shows the polarity that corresponds to a fresh, observed turn. **FWD** means left and **REV** means right for the operator's reported mounting direction. It returns to idle when the result expires or the turn is measured. This field never sends a USB motor command. The phone can measure the cane heading, while the existing motor firmware reports commanded output pins and has no wheel or travel feedback.

### Voice-only corridor controls

Open the main Sarathi link in Android Chrome. A link with its access fragment starts the app automatically. Tap **Allow access** only if Chrome needs USB, audio or microphone permission. Speech recognition may use Chrome's online speech service. After connecting, say **Sarathi, navigate**, **Sarathi, status**, or **Sarathi, stop**. A destination phrase such as **Sarathi, navigate to the peach wall** records the requested landmark in the current page. The engine reports local obstacles and openings. It cannot locate the landmark or confirm arrival, and voice commands never arm the motor.

## Experimental straight-path recovery

On a test deployment of this branch, add `?mode=path` before the access fragment of the HTTPS phone link. This mode uses the same ESP32 USB sensor and cloud camera observation pipeline as the corridor view. Keep the motor battery disconnected, use a sighted operator on a clear, level corridor and verify floor calibration and camera/grid alignment first. This is a supervised experiment with estimated displacement.

1. Measure the operator’s normal step length over a marked distance and enter it in metres. Mount the phone rigidly pointing in the same direction as the cane.
2. Face along a marked original line and tap **Start straight path test**. The initial heading and position define the reference for the entire run. Allow motion and orientation access if requested.
3. Introduce a stable obstacle under the observer’s control. Observe the side inspection cue, move around the obstacle and watch the estimated signed lateral offset. Inspect each proposed direction before moving. If the return side is blocked but the forward lane is observed open and aligned, the engine reports **passing_obstacle**. If no suitable lane is available it holds.
4. Observe **rejoining** and the corrective turns toward the marked line. **following** requires the estimated lateral-error bound and heading to be within the test tolerances. Compare the displayed offset to actual floor markings throughout.
5. If a tracking gap, excessive estimated uncertainty, an unsafe floor or unavailable camera causes HOLD, stop and inspect the environment. A lost tracking session requires a new deliberately established reference. Stop ends the session. Never restart solely to hide a tracking error during a detour.

The browser version estimates travel from acceleration peaks, an entered step length and phone orientation. It has no visual-inertial odometry provider, and cane swinging, sliding, missed steps and compass drift can invalidate its estimate even when the reported uncertainty is low. The heuristic uncertainty increases per detected step and exceeds the test limit after a short run. The algorithm follows a straight local reference segment and does not consume the GPS route polyline. The local image comparison bench is designed for stationary observations, so real moving-camera testing requires a separately authorized deployment using AWS Rekognition. Existing cloud deployments need updated code from this branch before the new mode works.

Run the deterministic recovery checks locally with `python -m pytest guidance/test_path_recovery.py -q` and `node --test guidance/test_path_tracker.cjs`.

## GPS destination route experiment

Use `?mode=gps` on an HTTPS deployment built from this branch. The new `/api/route` endpoint uses Amazon Location SearchText and CalculateRoutes in pedestrian mode. The updated template uses a dedicated routing function with those two permissions, so route requests do not occupy the fast sensor decision handler. Existing deployments require a code and template update before this URL mode can be used.

- Mount the phone securely, disconnect motor power and use a sighted operator. Verify the two-sensor stream, floor baseline, rear camera and absolute phone orientation first. Allow precise GPS, camera, USB, microphone and motion access.
- Enter a destination or say **Sarathi, navigate to [destination]**. Choose a matching place on screen or say **Sarathi, option one**. The app calculates a walking polyline, reports ETA and follows the current segment's heading. Read out upcoming instructions with **Sarathi, status** or inspect the screen.
- Verify progress along a marked pedestrian corridor with a known bend. GPS fixes outside 25 m reported accuracy or older than 12 seconds withhold cues. Three consecutive substantial deviations request a new pedestrian route from the active fix. At least two accurate destination-near fixes are required before reporting arrival.
- Introduce a controlled obstacle off the roadway. The current VL53L5CX grid, VL53L0X floor and camera must agree on a visible candidate. The app saves a local detour reference, estimates the lateral displacement from mounted-phone steps and freezes the committed GPS progress while recovering. Once local offset and heading are estimated aligned it rechecks the GPS path. Stop and re-establish a known reference if the motion estimate fails. A crossing instruction or recognized crossing feature produces HOLD, without a crossing clearance cue.
- Say **Sarathi, stop** or tap **Stop route** to end navigation. No GPS route command arms the motor.

The experimental step estimate is not ground truth and can drift. GPS cannot establish sidewalk-level or sub-metre lateral position. GPS guidance currently requests only observed openings and turn inspections. Real walking, recognition quality, absolute-heading accuracy and route service availability need supervised testing. Local automated validation uses scripted GPS fixes, provider responses and camera label fixtures. The stationary comparison bench cannot support moving-camera recognition; use the updated cloud deployment for a supervised outdoor test.

## Phone-only GPS and camera test server

This isolated Windows test mode uses phone GPS, absolute orientation, step estimates and the rear camera. It sends frames to a local YOLO11n detector and requests pedestrian directions from HeiGIT. It does not require the ESP32. Camera boxes provide angular obstruction evidence only; there is no floor or metric range measurement. Use a sighted operator in a controlled pedestrian area. Motor commands are unavailable on this server.

1. Install the local dependencies `ultralytics`, `Pillow`, and `requests` if needed. Download the official `yolo11n.pt` model to `.phone-test/yolo11n.pt` and configure `ORS_API_KEY` privately in the server environment (or provide `--ors-env-file` with the existing local configuration path).
2. Run `python guidance/phone_camera_server.py --port 8791 --weights .phone-test/yolo11n.pt --public-host <private-tailscale-host>:8443` from the repository. Serve `127.0.0.1:8791` on its private Tailscale HTTPS port with `tailscale serve --bg --https=8443 http://127.0.0.1:8791`.
3. In Android Chrome open the private HTTPS URL with `?mode=gps-camera`. Tap Start camera test, allow rear camera and precise location, and hold the phone steadily in the intended walking direction. Check the live detection boxes.
4. Search for a nearby place and select the correct result. The engine displays route distance, current instruction and recovery phase. For local detours, enter a measured step length and have a sighted observer check each move. Observe the change from detour or passing obstacle to rejoining and following. Deliberately move well away from the walking route under supervision to test GPS rerouting.
5. Stop the route before ending the experiment. To remove the private test proxy later, run `tailscale serve --https=8443 off`.

## Local hardware integration without AWS

The same private YOLO/HeiGIT test server supports `?mode=indoor-hardware-local` and `?mode=gps-hardware-local`. These modes connect the ESP32 directly to Android Chrome over USB-C OTG and use the existing sensor-fusion decision engine. They require neither AWS credentials nor the motor battery. Keep the motor and its power disconnected throughout this observation-only test.

- Before connecting the phone, check both sensors individually on the laptop serial port. The existing USB bench may print `L0X mm=...` and `L5CX mm` with four rows; these are useful observations, but lack device sequence, boot and timestamp metadata. Navigation holds for arrival-only packets. The repository's `engine` PlatformIO `native` environment emits schema 2 JSON over native USB and keeps the motor outputs stopped. If a firmware change is approved, build and upload that environment with `pio run -e native -t upload --upload-port COM5` from `engine` after closing other serial readers. Confirm the actual port first.
- Disconnect the ESP32 from the laptop and connect its native USB port to the Android phone using a data/OTG cable. Open the hardware mode over the private HTTPS link. Tap **Connect ESP32 and camera**, choose the USB serial device, allow camera/motion access, and keep the rig stationary over level floor while 15 floor readings are collected. Verify the sensor and camera orientation, then check the alignment confirmation. If the legacy bench needs initialization, the manual **Initialize sensors** control first waits for an idle-output reply before sending the initialization command.
- Check the 16 forward cells and floor reading in the visible diagnostics. Invalid/too-near cells, missing ground data, stale or arrival-only telemetry and unverified alignment withhold route cues. The indoor grid allows a short supervised detour test with marked floor points; the GPS mode adds live pedestrian route tracking and rerouting outdoors. Neither mode commands the motor.
- The phone-only camera modes remain available for testing navigation logic before valid schema 2 telemetry is available. The local server does not substitute synthetic sensor readings for missing hardware.

## Indoor route mode on the phone-only test server

Open the same private HTTPS server with `?mode=indoor-camera`. No GPS coordinates or online route request are used. The grid is 6 m by 6 m, each square represents 0.5 m, and the selected start-to-destination line defines the original path. Choose physical positions corresponding to the scale of the grid (2–4 m apart works well for a short test).

1. Tap **Start camera test**, allow the rear camera, microphone and motion sensors. Check that the live camera boxes appear and phone orientation updates.
2. Tap **Mark start**, choose a point (green), then choose a second point (red). Measure normal step length and enter it. Stand at the actual start, hold the phone steadily pointing directly at the actual destination, then tap **Start indoor route**.
3. The dashed line is the intended route; the blue point is the step-based estimated position in the same frame. Test with a chair, person or other recognizable obstacle, with a sighted observer. The backend uses the camera only to identify potentially obstructed viewing directions. Observe **detour**, **rejoining**, and **following** as the estimated position returns toward the line. Near the destination it stops and reports estimated arrival after a second fresh camera observation.
4. For voice control, say **Sarathi, mark start**, **Sarathi, mark destination**, **Sarathi, start indoor navigation**, **Sarathi, status**, **Sarathi, repeat that**, **Sarathi, pause**, **Sarathi, resume navigation**, or **Sarathi, stop**. Marking commands select which point the next grid tap sets. Pause preserves the position estimate; if tracking failed, resume requires a deliberate restart from the marked start.

The position estimate depends on measured step length and phone orientation. Sliding the phone, rotating it independently of the body, undetected steps and drift can produce misleading offsets. Recognized camera objects do not establish real clearance or safe floor conditions. Keep the experiment supervised and compare the blue marker with the real floor position.

## Bluetooth fallback and physical indoor marking

The `engine` PlatformIO environment `native-ble` preserves native USB schema-2 output and adds a read-only Bluetooth service named **Sarathi-Sensors**. Its 56-byte paired sensor packet carries real device tick and sequence values and the complete forward grid, including missing cells. There is no motor-command characteristic. Use the motor battery disconnected.

For browsers that can access Web Bluetooth, the phone can open `?mode=indoor-ble-local` or `?mode=gps-ble-local`. If Android's browser does not discover the board, start `phone_camera_server.py` with `--ble-python <path to Python with bleak installed>` and use `?mode=indoor-relay-local` or `?mode=gps-relay-local`. The laptop reads Bluetooth and the phone retrieves fresh sensor pairs over the existing private HTTPS link. The ESP32 can be USB-powered by the phone and the laptop must remain within Bluetooth range. The relay discards stale data and releases its connection when idle.

To mark real indoor locations, enter a measured step length, hold the phone steadily at the start, and tap **Record start here** or say **Sarathi, mark start here**. Walk to the intended destination and tap **Record destination here** or say **Sarathi, mark destination here**. The estimated displacement defines a straight route on the grid. For this test, keep the measured route between 0.5 and 5.5 m. Return physically to the green start, face the real destination, and start indoor navigation. The coordinate estimate is step-based and needs comparison with a measured floor distance. Keep the motor disabled and use a sighted observer. Manual grid marking is also available.

## Outdoor demo using Google Maps

Use `?mode=gps-relay-local&maps=google` on the local test server. Google Places Text Search (New) resolves a named destination; the user confirms one of the returned Google Maps places. Google Routes API requests pedestrian travel (`WALK`) and returns detailed walking geometry and maneuver instructions. The same GPS progress, local sensor and camera decision logic follows that geometry. A small physical detour preserves the original route and uses relative phone-motion estimates to rejoin it; substantial confirmed off-route GPS fixes request a replacement pedestrian route. Weak GPS, stale or invalid range data, unknown camera views and crossing indications cause HOLD.

Configure the Google Maps Platform API key server-side as `GOOGLE_MAPS_API_KEY` in the environment, or pass `--google-env-file <private .env path>` to `guidance/phone_camera_server.py`. Enable Places API (New) and Routes API in a Google Cloud project with billing configured. Restrict the key to those APIs. Do not commit the key. The provider selector also allows the existing HeiGIT routing service.

For the demo, power the ESP32 from the phone USB-C connection, use the laptop Bluetooth relay within its measured range, align the phone and front sensor, and calibrate the downward reading before selecting a destination. With the motor battery disconnected and a sighted observer, test a nearby pedestrian route with a clear sidewalk, a controlled off-road obstacle, a blocked return direction and a deliberate missed turn. Confirm actual path recovery against physical landmarks rather than the phone's estimated displacement alone. Google walking routes can omit sidewalks or pedestrian paths; the app withholds crossing clearance and does not control the motor.

## Outdoor demo using Amazon Location Service

Open `?mode=gps-relay-local&maps=amazon`. The local backend uses Amazon Location `SearchText` and `CalculateRoutes` with `TravelMode=Pedestrian`; it reuses the existing route and sensor decision engine. In the AWS console, choose Asia Pacific (Mumbai), open Amazon Location Service → API keys, and create a short-lived key with `geo-places:SearchText` and `geo-routes:CalculateRoutes` for the default Places and Routes providers in `ap-south-1`. The key is held on the laptop and sent only to the Amazon Location API. Configure `AMAZON_LOCATION_API_KEY` as an environment variable or pass `--amazon-env-file <private file>` to the local server. The `--amazon-region` argument defaults to `ap-south-1`. No access key/secret pair is required for these API-key requests. A map tile permission is only required if map tile rendering is later added.

## Powered stand integration

Use the local bench server with `?mode=motor-stand` and the current USB bench firmware. Mount the connected cane securely with the driven wheel above the floor. Keep the AA pack switch off until everyone is clear and it is within reach. Leave the floor beam aimed at a stable surface in the fixture. The shown steering direction uses the same camera and sensor decisions as the voice app.

With the fixture attended and power on, tap **Run one stand pulse**. After the spoken Stop finishes, the app waits for a new decision and checks the selected side and floor again. A request expires after 4.5 seconds and sends at most one USB pulse. Tap **Cancel pulse** or leave the page to cancel the request. The web page sends Stop after at most 150 ms of acknowledged drive. The firmware independently limits a pulse to 800 ms if the phone disconnects. Switch the pack off if idle cannot be verified. An output acknowledgement reports the control pins. Observe the wheel to verify motion. This mode is for the stand and must not be used while a person is walking.

## Optional AWS phone deployment

**For a later authorized test only.** Deployment creates billable resources. Camera analysis sends images to AWS. The default [CloudFormation template](template.yaml) has no public endpoint on a fresh deployment. A nonempty `PhoneTokenHash` adds a public HTTPS page and an [API Gateway HTTP API](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-lambda.html). Lambda checks the bearer token for every data request. Use a dedicated short-lived test stack. Anyone with the token can generate charges. Route throttles are not a spending cap.

- The vision Lambda requests [Rekognition DetectLabels](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_DetectLabels.html) for boxes and image quality. A recognized object can veto columns. The service can miss small or unfamiliar objects. Check the visible result for each placement.
- The guide Lambda reads the most recent summary and runs the decision logic independently of image upload. DynamoDB contains summaries and scan state. The application does not write raw photos to S3 or DynamoDB. The 120-second TTL is for cleanup. The engine separately enforces 550 ms sensor and 1,200 ms camera limits.
- The phone captures and transports data. No AWS access keys go on the device. The page limits cloud requests to one image at a time and at most about 1.6 per second. The grid shows the measured round-trip time of the AWS decision. The local empty-view controls are hidden in cloud mode.
- When Android provides orientation readings, the page uses the rear camera direction to track relative turns. The server checks that the camera and range pair faced within 4° of each other. A tilt change over 8° from startup withholds a cue. The spoken 15° is a scan step. Measure the actual camera and sensor alignment before testing other turn angles.
- In the stationary turn test, the browser says **Stop** first and waits for speech to finish. It then needs a fresh direction result before speaking the angle. Keep motor power disconnected and turn the phone and cane together by hand. The phone measures motion of its mount. With the cane held still and the wheel free in the air, its orientation cannot measure the wheel's rotation.

With AWS CLI credentials on the computer, choose a region supporting Rekognition and a private artifact bucket in the same region. Set `$env:ARTIFACT_BUCKET` to the bucket name. From the repository root in a private PowerShell session, [package the Lambda sources](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-cli-package.html) and deploy.

```powershell
Set-Location guidance
$token = python -c "import secrets; print(secrets.token_urlsafe(32))"
$digest = $token | python -c "import hashlib,sys; print(hashlib.sha256(sys.stdin.read().strip().encode()).hexdigest())"
aws cloudformation package --template-file template.yaml --s3-bucket $env:ARTIFACT_BUCKET --s3-prefix sarathi-camera --output-template-file packaged.yaml
aws cloudformation deploy --template-file packaged.yaml --stack-name sarathi-camera --capabilities CAPABILITY_IAM --parameter-overrides "PhoneTokenHash=$digest"
aws cloudformation describe-stacks --stack-name sarathi-camera --query "Stacks[0].Outputs[?OutputKey=='PhoneUrl'].OutputValue" --output text
```

Open the resulting HTTPS URL in Android Chrome with the ESP32 connected. Keep the mounted cane still over level floor, verify the camera and grid alignment, and disconnect the motor battery before choosing **Connect**. Enter the token from your private terminal when prompted. Connect starts camera snapshots to AWS, USB readings, voice and floor measurement. Accept Chrome's camera and USB permissions when prompted. Reloading in the same tab reuses the access and floor baseline. Use a new tab with the original link for a new baseline when the mount changes. Close the tab to stop the test.

For a temporary link on your own phone, set `PhoneExpiresAt` to a Unix timestamp in seconds at deployment. The page can read the token from a private link ending in `/#access=<token>`. It clears the fragment on load and sends the token in the authorization header. Anyone with a copy of the link can use it until expiry, so avoid shared channels. Save the original link to reopen the bench after reloading.

After the authorized test close the tab and remove this dedicated test stack if finished with its state. The following cleanup deletes the test table and endpoint. It leaves the separate artifact bucket intact.

```powershell
aws cloudformation delete-stack --stack-name sarathi-camera
aws cloudformation wait stack-delete-complete --stack-name sarathi-camera
Remove-Variable token,digest
```
