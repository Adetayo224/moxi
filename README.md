# Delibot Robot

A mobile robot with an animated face, offline voice conversation, lidar mapping and navigation, and a servo operated compartment. This repository shows the current stage of the robot, which is the base for an emotion aware companion robot built with the Arduino UNO R4 WiFi.

## Current features
- Animated eyes and talking mouth on a 5 inch screen
- Offline wake word ("Hey Delibot") and voice replies (Vosk and Piper)
- Lidar mapping, named places and navigation by voice
- PS4 controller driving and web control page
- Servo operated compartment lid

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
