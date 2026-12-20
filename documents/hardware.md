# How Daredevil makes a decision

## A chair in the corridor

The live corridor bench pairs a mounted Android phone with an ESP32-S3 over USB. The board supplies a forward 4 × 4 range grid and a downward range. The phone supplies camera observations and a heading. On the local bench the phone sends observations to the laptop server. The hosted version uses an HTTPS API. The result is a guidance cue for the user.

1. Match camera regions to the corresponding depth columns. A chair-shaped region over distant returns is insufficient evidence for a turn.
2. Evaluate the intended corridor and the available sides. Report an open path, a blockage with a verified side, a blockage without a verified side, or uncertainty. A ground hazard interrupts progress.
3. Require two agreeing camera frames for an opening. Recheck the latest ranges before presenting a cue and discard expired guidance. Preserve the intended heading through uncertain views so that a rescan has a reference.

The default campus rehearsal exercises this logic with synthetic inputs. Recorded bench decisions can also be replayed, including the prior state that affected a turn. [Guidance implementation and API](../guidance/README.md) · [Phone workflow](../guidance/PHONE.md)

## Three distinct control paths

| Path | Inputs and decision owner | Output |
| --- | --- | --- |
| Phone corridor guidance | Camera, two optical range sensors and heading feed the guidance service | Spoken and on-screen cues |
| Connected ESP32 firmware | Forward grid, floor range and ultrasonic range feed local fusion, steering and safety checks | A bounded signed motor request subject to a local permit. BLE carries telemetry, heartbeats and stop requests |
| Powered stand fixture | Operator initiates a polarity pulse or measured-turn experiment over USB | An explicit motor command followed by stop and idle verification |

The connected protocol does not provide remote arming. Sonar can inhibit a request but cannot choose a side. For a missing heartbeat, stale data or ambiguous clearance, inspect the supervisor reason alongside the requested and permitted output. [Connected firmware and packet definitions](../ble_comm/README.md) · [Lateral interlocks](../engine/LATERAL.md)

## Voice, routes and cloud services

| Service | Role in the project |
| --- | --- |
| Amazon Transcribe | Converts streamed speech to text for the voice agent |
| Amazon Polly | Synthesizes spoken responses |
| Amazon Location Service | Looks up places and requests pedestrian routes from coordinates and a destination |
| Amazon Bedrock | Supports the voice and vision agent. Optional rehearsal review can select a sensor-verified candidate or abstain |

A pedestrian route supplies a larger-scale destination and heading. Nearby range evidence still determines whether the corridor looks open. Optional model review has no motor access. Provider-enabled local rehearsal uses separate launch flags and credentials. [Voice agent](../voice_agent/) · [Provider setup and data sent](../SARATHI-HANDOFF.md)
