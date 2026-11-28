# Delibot (pure Python)

Robot:      sudo ~/delibot_venv/bin/python app.py
            http://samfred.local:8000     (drive, map, places)
            https://samfred.local:8443    (same page, needed to talk from the browser)
Simulator:  python3 app.py --sim
Calibrate:  sudo python3 calibrate.py

Files
  config.py     all settings (pins, wheel size, lidar offset, speeds, voice paths)
  hardware.py   motors, encoders, MPU6050, D6 lidar
  slam.py       odometry, occupancy grid map, scan matching
  planner.py    A* path planner
  navigator.py  goal following, final heading, obstacle stop, web drive, controller drive
  maps.py       named maps, places and objects
  joystick.py   PS4 controller
  assistant.py  face on the screen, voice, "Hey Delibot", commands
  camera.py     camera with WebRTC (MJPEG fallback)
  app.py        web server
  data/maps/    one folder per map (created on first run)

PS4 controller
  left stick drive, right stick steer, D pad slow, R1 / L1 speed limit,
  Circle stop, Triangle go home, Cross talk, Options face or camera on the screen

Voice (robot mic, say "Hey Delibot" first; web page, just hold the button)
  go to the kitchen, take this to the table, go home, stop, turn left, turn right,
  turn around, move forward, where are you, what places do you know,
  start a new map (then yes), save the map, show the camera, show your face
