# Moxi

Moxi is a mobile companion robot that reads how you feel and responds with words, facial expressions and movement. It keeps people company while they work or live alone, reminds them to take their medicine, and brings small items to them in its compartment.

This repository shows Moxi at its current stage, and is being extended with an Arduino UNO R4 WiFi for the Hackster Emotion in Motion contest.

## Demo video
[![Watch Moxi on YouTube](https://img.youtube.com/vi/hZv5Vih0tvo/hqdefault.jpg)](https://youtu.be/hZv5Vih0tvo)

## Pictures

**Web control page**

![Moxi web control page](images/moxi%201.png)

**Moxi in action**

![Moxi demo](images/moxi%202.png)

## Current features
- Animated eyes and talking mouth on a 5 inch screen
- Offline wake word and voice replies (Vosk and Piper)
- Lidar mapping, named places and navigation by voice
- PS4 controller driving and a web control page
- Servo operated compartment lid

## Coming next
- Facial expression recognition with the camera
- Emotional movement, head tilt and nod, and LED matrix moods driven by the Arduino UNO R4 WiFi
- Touch and personal space reactions
- Medicine reminders and item delivery

## Bill of Materials
| Part | Qty | Purpose |
|---|---|---|
| Arduino UNO R4 WiFi | 1 | Motion, servos, LED matrix moods, touch and distance sensing, reminders |
| Raspberry Pi 4 (8 GB) | 1 | Vision, voice, face animation, navigation |
| Raspberry Pi Camera v2 NoIR | 1 | Face and expression detection |
| WitMotion D6 dTOF lidar | 1 | Mapping and obstacle detection |
| MPU6050 IMU | 1 | Orientation and motion sensing |
| INMP441 I2S microphone | 1 | Voice input |
| Speaker (3.5 mm) | 1 | Voice output |
| 5 inch HDMI display | 1 | Animated face |
| JGA25 370 DC gear motor, 12 V, 170 RPM | 2 | Drive wheels |
| TB6612 motor driver | 1 | Motor control |
| MG90S metal gear servo | 3 | Lid, head tilt, head nod |
| Touch sensor | 1 | Reacts to being patted |
| Ultrasonic distance sensor | 1 | Personal space reactions |
| Battery pack and voltage regulators | 1 | Power |
| 3D printed chassis and body | 1 | Structure |
| PS4 wireless controller | 1 | Manual control |

## Author
Saka Adetayo Muhammed, Samfred Robotics, Ogbomoso, Nigeria. Portfolio: https://adetayosaka.vercel.app/
