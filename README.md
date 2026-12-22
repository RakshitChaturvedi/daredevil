# Daredevil

*An assistive cane for winter commutes.*

**Daredevil is an assistive cane prototype for people who are blind or have low vision, with a focus on winter commutes. It gives spoken obstacle cues and holds directional guidance when its camera view is unclear.**

![Illustration of a commuter using a white cane on a misty winter morning](documents/images/winter-commute.jpg)

*Illustration of the winter commute use case.*

A familiar sidewalk can still have unexpected obstacles on a dim winter morning. Daredevil combines distance measurements from the cane with the mounted phone’s camera and heading. It uses that evidence to give a short spoken warning or suggest which side to recheck. When the view is too dark, blurry, or out of date, the guidance engine enters **Hold** and waits for a fresh reading before suggesting a direction.

![Team Powerpuff Girls assembling sensors and wiring on the cane](documents/images/team-assembly.jpeg)

## How it handles a dim commute

| What happens | What Daredevil does |
| --- | --- |
| An obstacle blocks the next few steps | The forward sensor measures distance across 16 zones. The app compares nearby returns with camera detections and can speak an obstacle warning. |
| The floor height changes | A downward-facing sensor compares its reading with a clear-floor baseline. A possible step or drop interrupts guidance. |
| The phone camera view is unclear | The engine withholds a directional cue until it has fresh evidence. The user can pause and recheck from their current position. |

## What AWS does

Amazon Rekognition checks camera frames for object detections and image quality. An AWS Lambda guidance function combines that information with fresh sensor readings. Amazon API Gateway connects the phone to the backend, and Amazon DynamoDB keeps recent scan state available between requests. [System architecture](documents/architecture.md)

## Try the low-light example

Run the local replay with Python 3.11 or newer from the repository root.

```powershell
python -B guidance/demo.py --port 5175
```

Open [the replay viewer](http://127.0.0.1:5175/) and choose **Dark camera** to see how poor or expired visual evidence produces **Hold**. The replay uses synthetic inputs. Physical chair trials, powered turns under load, and live route lookup from the target campus remain pending. Outdoor winter and fog performance still need field validation. [Testing and evidence](documents/testing.md) · [Project handoff](SARATHI-HANDOFF.md)

[Hardware and firmware](documents/hardware.md) · [Android phone and fixture guide](guidance/PHONE.md) · [Sensor capture tools](tools/README.md) · [Webots tests](WEBOTS_TESTING.md)

Built by **Team Powerpuff Girls** for [Winter Hacks](https://www.wemakedevs.org/aws/winter).

