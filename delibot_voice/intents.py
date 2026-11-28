# What Delibot understands and how it answers. Edit freely.
# phrases: what you might say (simple English words only, all lower case)
# replies: one is picked at random. {time}, {date} and {temp} are filled in.
# mood: happy, normal, sad

WAKE = ["hey deli bot", "hi deli bot", "hello deli bot", "deli bot", "hey daily bot", "hey delhi bot", "hey delivery bot", "daily bot"]

INTENTS = [
    {"name": "greet", "mood": "happy",
     "phrases": ["hello", "hi", "hey", "good morning", "good afternoon", "good evening"],
     "replies": ["Hello! It is nice to see you.", "Hi there! How can I help you today?"]},
    {"name": "how_are_you", "mood": "happy",
     "phrases": ["how are you", "how are you doing", "how is it going", "are you okay"],
     "replies": ["I am doing great, thank you for asking. My wheels are ready to roll.", "I feel fantastic. All my sensors are working."]},
    {"name": "name", "mood": "happy",
     "phrases": ["what is your name", "who are you", "tell me your name", "introduce yourself"],
     "replies": ["I am Delibot, an autonomous delivery robot built by Samfred Robotics."]},
    {"name": "maker", "mood": "happy",
     "phrases": ["who made you", "who built you", "who created you", "who is your creator"],
     "replies": ["I was built by Saka Adetayo at Samfred Robotics in Ogbomoso, Nigeria."]},
    {"name": "abilities", "mood": "normal",
     "phrases": ["what can you do", "what do you do", "how can you help me", "what is your job"],
     "replies": ["I can map a building with my lidar, drive myself to any place you choose, carry items in my compartment, and talk with you."]},
    {"name": "how_work", "mood": "normal",
     "phrases": ["how do you work", "how do you see", "how do you move", "how do you know where you are"],
     "replies": ["I use a laser scanner called a lidar to see walls and obstacles, wheel encoders and a gyroscope to feel my movement, and a camera to watch the way ahead."]},
    {"name": "time", "mood": "normal",
     "phrases": ["what time is it", "what is the time", "tell me the time"],
     "replies": ["It is {time}."]},
    {"name": "date", "mood": "normal",
     "phrases": ["what is the date", "what day is it", "what is today", "what is the date today"],
     "replies": ["Today is {date}."]},
    {"name": "temperature", "mood": "normal",
     "phrases": ["what is the temperature", "how hot is it", "are you hot"],
     "replies": ["My sensor reads {temp} degrees."]},
    {"name": "joke", "mood": "happy",
     "phrases": ["tell me a joke", "say something funny", "make me laugh", "tell a joke"],
     "replies": ["Why did the robot go on holiday? Because it needed to recharge its batteries!",
                 "I tried to catch some fog yesterday. I mist.",
                 "Why was the robot so tired? It had a hard drive."]},
    {"name": "deliver", "mood": "normal",
     "phrases": ["can you deliver", "deliver something", "carry this", "take this", "open your lid", "open the box"],
     "replies": ["Sure. Put the item in my compartment, then choose the place on my map and I will take it there."]},
    {"name": "nigeria", "mood": "happy",
     "phrases": ["where are you from", "where were you made", "where do you live"],
     "replies": ["I am proudly made in Nigeria, in Ogbomoso, Oyo State."]},
    {"name": "love", "mood": "happy",
     "phrases": ["i love you", "you are cool", "you are smart", "good robot", "well done"],
     "replies": ["Thank you! That makes my circuits glow.", "You are very kind. I like you too."]},
    {"name": "thanks", "mood": "happy",
     "phrases": ["thank you", "thanks", "thank you very much"],
     "replies": ["You are welcome!", "Any time!"]},
    {"name": "bye", "mood": "sad", "end": True,
     "phrases": ["goodbye", "bye", "see you later", "good night", "go to sleep", "that is all"],
     "replies": ["Goodbye! Call me when you need me.", "See you later!"]},
]

NOT_UNDERSTOOD = ["Sorry, I did not catch that. Can you say it again?", "I am still learning. Please ask me something else."]
LISTENING = ["Yes?", "I am listening.", "Yes, how can I help?"]
