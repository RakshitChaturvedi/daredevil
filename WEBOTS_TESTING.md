# Sarathi test suite

Run from the checkout root in PowerShell. You need Python 3, Node with node:test and Webots R2027a for Windows with its included g++ compiler. The launcher also recognizes the existing Codex Python and Node installations. For other Webots locations set WEBOTS_EXE to the full path to webots.exe. No physical port, AWS or board is used.

    .\test_connected.ps1
    .\test_connected.ps1 -Webots
    Invoke-Item .\ble_comm\tests\report.html

The first runs protocol, fusion, noise and loss tests, then Node hands-free and C++ bridge tests. Windows builds the fixture with static runtime libraries so Node and the command-line playground can launch it from a fresh shell. The second repeats these checks, compiles the supervisor assertions, starts the Webots world, verifies the run token and exports a report before returning nonzero if any required scenario fails. Running the .wbt by itself does not start the batch. Inspect ble_comm/tests/webots.log for startup problems. The active controller is ble_comm/tests/controllers/drive/drive.py. The older drive/drive.py outside controllers is not used.

Use .\test_connected.ps1 -Play for interactive sensor inputs. See ble_comm/README.md for the four input fields. The updated 56-case suite supersedes the original 19-case description.

## Interpretation

Each scenario runs the production C++ decision, steering, supervisor, fusion and packet code through a host fixture. It uses synthetic calibration (1106 mm) and starts armed except during disarm tests. The harness reduces 64 simulated forward rays to the 16 nearest 2 by 2 cells, adds the floor and sonar measurements, processes the C++ notification through the Python BLE decoder and returns an acknowledgement with an injected 8 ms offset. CPU time excludes transport and simulator stepping. The actual JavaScript handler and a stop phrase are exercised separately in Node. Frames are spaced 128 ms apart. Positive PWM requests right. Negative requests left. Max magnitude 64.

* Static scenes exercise both open sides, center, occlusion, close range, blocked paths, ground changes, sensor disagreement and sonar-only warnings.
* Time sequences check jitter, reversal, direction via wheel encoder, noisy inputs, return to clear and transient fault recovery.
* Faults include held sample identifiers, age, skew, incomplete and invalid ranges, pose loss, missing acknowledgements, mismatched CRC, disarm, stall, stop, watchdog gap, disconnect, stop latch and compound hazards. The freeze injects a time discontinuity, not a physical CPU hang.
* Prescribed approaches start 1500 mm from an edge or target and advance at 400, 750 and 1200 mm/s. Test objects are 10 and 20 cm drops, a 12 cm rise, a wall and a flat control. Each hazard must cause a warning by 600 mm and the correct label at least once. The distance is the first warning of any type, not necessarily the correct label. Directional motion is forbidden in these approaches. Static classification caveats are shown as REVIEW. A failed required assertion always returns nonzero.

## Inspect and reproduce

    Import-Csv .\ble_comm\tests\summary.csv | Where-Object { $_.pass -eq 'False' -or $_.finding }
    Import-Csv .\ble_comm\tests\frames.csv | Where-Object scene -eq wall_1200 | Format-Table axle_mm,floor,sonar,left,right,alert,pwm

Report rows expand to show traces. frames.csv also contains all 16 forward cells, the raw floor and sonar before fault injection, host processing time in ns, signed request, applied simulation command and encoder. ack 1 denotes heartbeat, 2 stop and 0 rejection. The permit expiry probe must always read zero. The report file is overwritten only after a complete simulator run. Archive the CSV and JSON files before repeating to compare results. metrics.json contains synthetic confusion counts, transport corruption, noise, loss, timeout and desktop timing results. browser_metrics.json covers local JS exchanges with mocked Bluetooth.

No real BLE pairing, microphone transcription, speech audibility, hardware GPIO, physical stall, loaded wheel, contact dynamics, walking response, ambient interference or safe stopping distance is established. The base is repositioned kinematically, so the encoder checks wheel rotation without proving the person clears an obstacle. Use the suite for software regression only.

## Wall versus step update

Use .\share_results.ps1 to regenerate the PDF and PNGs from the saved traces, or .\share_results.ps1 -Webots to rerun the full suite first. On another Python installation run python -m pip install -r ble_comm/tests/requirements-share.txt. The scripts use the bundled Python when present. The PDF and three standalone images appear under ble_comm/tests/figures.

The previous 55/56 result is frozen in ble_comm/tests/baseline_wall. Run python ble_comm/tests/compare_wall.py for a dependency-free exact comparison. It requires the same sensor inputs and scene order, ignores variable desktop CPU nanoseconds, and rejects any change except the intended obstacle label and veto reason in six scenes. If an input or result changes, inspect the new run before publishing. The generator is specific to this regression and will refuse to publish the supplied claims for mismatched data.

The decision engine estimates the range of a vertical obstruction from a shortened floor reading using the 24 degree pitch and 54 mm fore-aft difference in sensor origins in this world. The floor reading times 0.914 plus 54 mm is compared to the two middle columns of the forward grid. Two consecutive near rows in one column must agree within 65 mm. A matching return yields an obstacle warning and keeps the motor inhibited. The terrain latch is preserved. Drop and rise tests remain mandatory. The threshold is provisional and applies to this fixture. Check other inclinations, mixed objects and actual sensor interference on a secured fixture before any use.

The active firmware target is pio run -e connected from engine. No board was flashed.
