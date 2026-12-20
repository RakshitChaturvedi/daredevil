# Sarathi build and test handoff

Updated December 20, 2026.

Sarathi now has a live Android corridor bench, an isolated campus rehearsal, and a decision recorder for replaying physical sensor input. The latest build was deployed to the existing `sarathi-camera` AWS stack. The circuit, firmware, and motor command protocol were preserved.

## What changed

| Area | Change |
| --- | --- |
| Corridor decision | The decision engine combines the 4 × 4 forward depth grid, camera regions, downward range, and mounted phone heading. It reports whether the intended path is open, blocked with a verified side, blocked without a verified side, or uncertain. |
| Camera relevance | A camera box or changed region is matched to nearby depth in the same horizontal columns. A box over distant returns cannot select a turn by itself. A nearby region overlapping an adjacent column can make that edge uncertain. |
| Heading and confirmation | The app retains the intended bearing through uncertain views. **Use current heading** resets it. An opening requires two agreeing camera frames. The phone rechecks the latest range grid and drops an expired cue. A single clear edge can suggest a stationary rescan. |
| Phone and voice | The local and hosted phone flows use the corridor engine by default. Voice commands support **Navigate**, **Status**, and **Stop**. Spoken destinations can be used by the optional map preview. The live corridor view reports nearby openings and obstacles. |
| Powered stand | `/fixture` checks motor polarity with one supervised pulse per request. `/fixture/steer` checks a measured turn with fresh sensor evidence and a bounded pulse count. The existing USB sequence checks idle with `?`, requests `FWD` or `REV`, then sends `STOP` and verifies idle. |
| Campus rehearsal | `/rehearsal` runs a synthetic stationary 360° scan, a chair detour, a floor hazard, a recheck, and a route turn. It uses the same corridor engine. Test either turn direction and feed in simulated or manually measured phone headings. |
| Maps and model | The local rehearsal can request a pedestrian route from the existing Amazon Location provider and rehearse its initial direction and first significant turn. The optional vision review uses the existing Sarathi vision model, typically Amazon Nova 2 Lite, and can choose a sensor-verified candidate or abstain. Model output is advisory and has no motor access. |
| Decision replay | **Decision recording** exports up to 300 guide decisions with synchronized camera summaries, ranges, heading, and prior decision state. `replay_trace.py` reruns those inputs. `model_review.py` can review a selected frame when supplied with the corresponding JPEG. |
| AWS and Android access | The existing AWS endpoint now serves both the phone app and rehearsal. It uses the same private access token. The local Android launcher accepts a port so it can use a running bench on an alternate port. |

## Run on a laptop

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r guidance/requirements-dev.txt
.\.venv\Scripts\python.exe -B guidance/phone_server.py --port 18791
```

Open [Campus rehearsal](http://127.0.0.1:18791/rehearsal) and select **Run route**. Advance through the route and use **Simulate next heading reading** for each turn. Add `?side=left` to mirror the chair. Use [the phone bench](http://127.0.0.1:18791/) for the camera and USB workflow. The default rehearsal needs no phone, AWS credentials, or hardware.

## Run on Android

### Deployed HTTPS app

Open the original private Sarathi access link in Android Chrome. **Open campus rehearsal** runs the synthetic demo. **Allow access** starts the live camera and USB bench. To check the cane, boot and connect the ESP32 with the motor battery off, allow USB and camera access, and verify that the front grid, floor baseline, and phone orientation are updating. Keep the cane stationary on the stand and verify that the camera and depth columns agree from behind the handle.

To recover the base URL from AWS, use the team profile and region:

```powershell
aws cloudformation describe-stacks --stack-name sarathi-camera --region ap-south-1 --query "Stacks[0].Outputs[?OutputKey=='PhoneUrl'].OutputValue | [0]" --output text
```

The base URL is public and guide requests require the private token. If the access window expired, a stack operator can renew it. Keep the token, pairing codes, and captured phone data outside the repository.

### Local bench or view-only screen mirror

1. Connect the laptop and Android phone to the same trusted Wi-Fi. Install [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools). On the Redmi Note 10S, tap **Settings → About phone → MIUI version** seven times, then open **Settings → Additional settings → Developer options → Wireless debugging**.
2. With the server running, run `python guidance/connect_phone.py --port 18791`. Use the pairing dialog's address and code if needed. Enter the address on the main Wireless debugging screen when the launcher asks for the connection address.
3. In Android Chrome, open the loopback link printed by the launcher. Use `/rehearsal` for simulation or the root page for the bench. Leave the terminal open while using the tunnel.
4. To mirror an already connected device, run `adb devices` and then `scrcpy --serial=<device-address> --no-control --no-audio`. The deployed site can be opened independently of the ADB tunnel.

iPhone Chrome can display the hosted rehearsal. Sarathi's ESP32 browser connection requires Android Chrome and WebUSB. [Chrome USB support](https://support.google.com/chrome/answer/12576972?hl=en)

## Optional local Maps and vision review

Install the voice-agent requirements in the server environment and use an existing AWS credential profile with Amazon Location and Bedrock permissions. The model settings are shared with the voice agent. See [the environment example](voice_agent/.env.example).

```powershell
.\.venv\Scripts\python.exe -m pip install -r voice_agent/requirements.txt
.\.venv\Scripts\python.exe -B guidance/phone_server.py --port 18792 --maps --model-review
```

Open [the provider-enabled rehearsal](http://127.0.0.1:18792/rehearsal?maps=1&model=1). Enable the map checkbox, grant location permission, and enter the full destination and campus when asked. The request sends GPS and the destination to Amazon Location. The model review button sends a synthetic chair image and matching measurements to the configured vision model. The cloud-hosted rehearsal uses synthetic inputs. The optional provider controls described here run through the local server.

## Diagnose an unexpected decision

1. On the stationary phone bench, expand **Decision recording** and select **Record decisions**. Recreate the problem with the motor battery disconnected and save the trace.
2. Replay the trace from the repository root:

   ```powershell
   python guidance/replay_trace.py path/to/sarathi-decisions.json
   ```

3. Compare the recorded and replayed turn, path state, lane evidence, and reason. To compare another version, add `--engine-dir path/to/other-checkout/guidance/src`. For optional model review of a matching JPEG, run `python guidance/model_review.py path/to/sarathi-decisions.json path/to/frame.jpg --frame 0`.

The original physical chair failure had no synchronized recording in this workspace. Synthetic replay exposed two behaviors in the old engine. A camera chair box could steer right over clear depth and could veto the open left side when depth showed the obstacle on the right. The new cases cover distant camera boxes, nearby regions spilling across columns, unknown depth, and heading retention.

## Verified and pending

| Check | Status |
| --- | --- |
| Automated checks | 36 guidance and mocked AWS tests, 10 USB tests, 6 navigation tests, and 9 hands-free voice tests passed. |
| Rehearsal | Both directions completed the scan, turn, floor stop, recovery, and route turn with simulated hardware. The right turn produced `REV → STOP` at +15° and the left turn produced `FWD → STOP` at −15°. |
| AWS deployment | The original URL served the updated phone, rehearsal, and measured fixture pages. An unauthenticated rehearsal API request returned HTTP 401. |
| Redmi Note 10S | Wireless ADB pairing and view-only mirroring worked on Android 13. Chrome reached the access screen. At that check the phone had no ESP32 connected and needed the private token. |
| Physical chair, powered turns, and campus walk | Still need supervised testing. The phone measures rotation of the mounted cane body. A wheel spinning with the body held still can verify direction and stop. |
| Live Maps and model | Provider response handling was tested with mocks. Live model inference and route lookup from the target campus remain to be verified. Indoor destination routing requires a map or verified landmarks. |

Run the regression checks:

```powershell
Push-Location guidance
..\.venv\Scripts\python.exe -B -m unittest discover -v
node --test test_usb.cjs
Pop-Location
```

See the [phone and fixture runbook](guidance/PHONE.md), [guidance API documentation](guidance/README.md), and [hardware bring-up history](AEGIS-Build-Log.md) for additional detail.
