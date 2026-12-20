# Android USB-C camera bench

Use a **stationary stand with the motor battery disconnected**. Keep the board's USB supply separate from the motor battery. Do not walk with the test rig or use the results as mobility advice. There is no wheel command in the phone path.

The phone hosts the ESP32-S3 over USB and captures the rear camera. On the local bench, Wi-Fi carries the phone's requests through a private Android Debug Bridge (ADB) tunnel to a laptop. The laptop runs the image comparison and decision logic. On AWS, the same page can call a hosted API over HTTPS without the laptop or ADB.

## Campus rehearsal

Open `/rehearsal` on the local bench server. The default walkthrough runs a simulated stationary 360° scan, finds an opening in the map direction, turns away from a chair, stops at a floor hazard and resumes after a recheck. Add `?side=left` to mirror the chair. The default route and all sensor readings are synthetic. The rehearsal has no USB or motor access.

Use **Simulate next heading reading** to exercise the turn from a laptop. For a phone orientation check, leave motor power disconnected and use **Use phone heading** with the cane held stationary before turning it by hand. To use the local server from Android, run `python guidance/connect_phone.py --port 18791` if the bench is listening on 18791, then open `http://127.0.0.1:18791/rehearsal` on the phone.

The default rehearsal uses no paid provider calls. To enable the optional Amazon Location and vision previews, use the Python environment with the voice agent requirements and start `python guidance/phone_server.py --port 18792 --maps --model-review`. Open `/rehearsal?maps=1&model=1`. The map checkbox sends the acquired GPS fix and spoken or typed destination to Amazon Location. The model button sends a synthetic image and its matching measurements to the configured vision model. The review can propose a candidate or abstain. It never issues motor commands. The optional map preview uses the first route segment and first significant change of bearing for rehearsal. It does not track campus arrival.

For a hardware check, use the secured fixture described below. With the wheel suspended, verify direction and idle after the pulse. To verify a measured steering angle, the fixture has to let the cane and phone turn together. A spinning wheel with the body held still gives no turn feedback.

## 1. Check the laptop first

On this PC, open [the camera bench](http://127.0.0.1:8790/) if the server is already running. Choose **Try box test**. Two generated JPEGs go through the local detector. Look for four highlighted cells on the left, **Region / Region / No region / No region**, and **Hold**. This test uses no camera or USB data. Choose **Stop all** to clear it.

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
4. Put the 30 cm tall box 30 cm in front, first on the left, then the right, then across the centre. Keep the phone and cane fixed. Record the camera columns, number of valid grid cells, floor distance and hold reason for each position. **No region** means the detector found no qualifying camera change in that column.
5. If the box is outside the crop, adjust the fixed mount, recheck alignment and recapture the empty view. At a 60 cm sensor height the top of a 30 cm box 30 cm ahead is about 45° below horizontal. The actual sensor tilt and phone height matter. Do not assume both can see the box.
6. Choose **Stop all** before unplugging. Press Enter in the launcher to remove its forward and disconnect. Disable Wireless debugging and forget the paired computer if no longer needed. Stop any server you started separately.

For a stationary turn test, tap **Enable voice**. Face the intended corridor and choose **Use current heading** under **Decision recording**. With alignment verified and the floor calibrated, place a chair slightly to one side and leave the other side open. Check the reported direction from behind the handle. The app can suggest an in-place scan when only one edge is visible and a two-column opening cannot be verified.

### How to read a hold

- The local detector compares a small reference image against new JPEGs on the laptop. Shadows, exposure changes, a moving camera or an object already in the reference can invalidate this test. A large change requires a new empty view. The application writes no camera files. The reference is held in laptop memory, with up to eight scans and inactive entries evicted on the next request after two minutes. Stop the server to clear memory immediately.
- The current plain-text stream has USB receipt times only. Direction stays disabled. Schema 2 adds boot identity, ordering and device ticks for pairing. USB buffering can still affect freshness. The phone uses a single stationary heading and cannot measure a 360° sweep.
- An incomplete 4 × 4 grid, very close return, bad floor, failed calibration, expired frame or missing connection blocks a cue. Camera regions are compared with nearby range returns in the same columns. A region with no nearby return cannot choose a direction. Missing depth keeps the affected lane uncertain unless a near return already blocks it. The dashboard displays observations only. Use the [replay viewer](README.md) to exercise simulated openings.

## Corridor observation mode

Open the deployed page with `?mode=corridor` before any access-token fragment. Keep motor power disconnected and use a sighted observer in a clear, level corridor. Connect while stationary and verify the saved floor baseline, forward-grid orientation, camera view and **Phone orientation active**. Begin with the corridor ahead, then rotate the cane in place. A sighted observer can reposition the cane between stops to collect another view.

The display reports **Opening detected ahead**, **Inspect left**, **Inspect right**, or **Hold**. It checks both adjacent depth columns, associates camera regions with nearby range returns, and requires agreement across separate camera frames. The intended heading is retained through uncertain views. Choose **Use current heading** to aim at a different corridor. The phone tracks completed turns. It cannot measure sideways position or establish a safe walking route. A demonstrated opening is an observation only. Keep using a conventional mobility aid.

Test the empty corridor first. Then place a visible chair on the left, on the right and across the centre. Pause between placements and step out of the camera view. Unknown depth in a candidate lane, stale camera frames, an uncertain floor and camera tilt can produce **Hold**. Record the display and any turn readings before moving the test rig.

The motor preview shows the polarity that corresponds to a fresh, observed turn. **FWD** means left and **REV** means right for the operator's reported mounting direction. It returns to idle when the result expires or the turn is measured. This field never sends a USB motor command. The phone can measure the cane heading, while the existing motor firmware reports commanded output pins and has no wheel or travel feedback.

### Replay a live decision

With motor power disconnected, open **Decision recording**, choose **Record decisions**, and recreate the scene in the same mount. Choose **Save decision trace** to export up to 300 engine decisions with the camera regions, forward grid in handle order, floor reading, heading, and decision history. The trace contains no camera images or access token. A recording with no frames means the phone received no completed engine decisions.

From the repository root, replay the inputs with:

```powershell
python guidance/replay_trace.py path/to/sarathi-decisions.json
```

Each row reports the recorded and replayed reason and turn, the state of the intended path, and the per-column evidence. Pass `--engine-dir` to inspect the same inputs with another checkout.

### Voice-only corridor controls

Open the main Sarathi link in Android Chrome. A link with its access fragment starts the app automatically. Tap **Allow access** only if Chrome needs USB, audio or microphone permission. Speech recognition may use Chrome's online speech service. When the page says **Listening**, say **Navigate**, **Status**, or **Stop**. The wake word is optional for these commands. **Heard** shows Chrome's top transcript locally, even when the app recognizes a different alternative. A destination phrase such as **Navigate to the peach wall** records the requested landmark on the current page. The engine reports local obstacles and openings. It cannot locate the landmark or confirm arrival, and voice commands never arm the motor.

## Powered stand integration

The deployed **/fixture** page runs a supervised USB polarity check without the laptop. Open it in Android Chrome with the ESP32 connected and the AA pack off. Once the cane is supported with bounded travel and everyone is clear, switch the pack on, confirm the setup and tap either **Pulse FWD** or **Pulse REV**. The page waits for the spoken Stop, sends that direction once, then checks the idle acknowledgement. Confirm the setup again for the other direction. This page has no navigation input and does not run a pulse automatically.

After checking both directions under load, use **/fixture/steer** for one measured turn on the same supported floor fixture. Connect with power off and wait for the new floor baseline and current phone orientation. Place a chair slightly left or right, leave room on the opposite side, and stay out of the camera view. Once the fixture is clear, switch on the pack, confirm the setup and tap **Start measured turn**. The phone speaks Stop and uses a new verified opening to select a direction and angle. One request allows at most three short pulses, with a fresh compatible opening and measured heading progress between pulses. The app reports Turn complete after it verifies idle and a settled angle within 3° of the target. It ends the test early if measurements are lost or the cane fails to turn as expected. Switch the pack off before moving the fixture or inspecting the wiring.

Use the local bench server with `?mode=motor-stand` and the current USB bench firmware. Mount the connected cane securely with the driven wheel above the floor. Keep the AA pack switch off until everyone is clear and it is within reach. Leave the floor beam aimed at a stable surface in the fixture. The shown steering direction uses the same camera and sensor decisions as the voice app.

With the fixture attended and power on, tap **Run one stand pulse**. After the spoken Stop finishes, the app waits for a new decision and checks the selected side and floor again. A request expires after 4.5 seconds and sends at most one USB pulse. Tap **Cancel pulse** or leave the page to cancel the request. The web page sends Stop after at most 150 ms of acknowledged drive. The firmware independently limits a pulse to 800 ms if the phone disconnects. Switch the pack off if idle cannot be verified. An output acknowledgement reports the control pins. Observe the wheel to verify motion. This mode is for the stand and must not be used while a person is walking.

## Optional AWS phone deployment

**For a later authorized test only.** Deployment creates billable resources. Camera analysis sends images to AWS. The default [CloudFormation template](template.yaml) has no public endpoint on a fresh deployment. A nonempty `PhoneTokenHash` adds a public HTTPS page and an [API Gateway HTTP API](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-lambda.html). Lambda checks the bearer token for every data request. Use a dedicated short-lived test stack. Anyone with the token can generate charges. Route throttles are not a spending cap.

- The vision Lambda requests [Rekognition DetectLabels](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_DetectLabels.html) for boxes and image quality. A region can identify a nearby depth obstacle and make an adjacent column uncertain when the region substantially overlaps it. The service can miss small or unfamiliar objects. Check the visible result for each placement.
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
