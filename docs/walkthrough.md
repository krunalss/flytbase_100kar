# Walkthrough: five minutes with the agent

Open the [live demo](https://huggingface.co/spaces/krunalss/drone-security-agent). If nobody used it
for two days it is asleep, and wakes up in a minute or two.

## 1. Real drone footage (2 minutes)

1. **Read the sentence at the top.** That is the whole video in one sentence.
2. **Press play.** The camera view shows the real pictures with a box around each person and vehicle.
   The map beside it is stitched from the same video. The yellow frame is what the camera sees now, and
   dashed boxes are cars that the agent remembers while they are out of view.
3. **Look at "Sees, Remembers, Reports"** below it. These are the three steps for each frame.
4. **Open the alert "Person loitering at car park, 09:21."** It says why it was raised, what the memory
   adds, and what to do next.
5. **Ask "How many vehicles passed by?"** The answer comes straight from the index, with its frames as
   evidence. Then ask "What did the person in the white shirt do?", which needs the AI model.
6. **Try the detector** on the frame you see, or on a picture of your own.

## 2. Simulated patrol (2 minutes)

The second tab has two days at a made-up property, with the events that the real clip does not have.

1. **Compare the days.** "22 Dec" shows what is new since the day before.
2. **Follow the person in the dark hoodie.** They loiter at the main gate at 00:01, and climb the back
   fence at 00:03. The second alert knows about the first.
3. **See the drone alert.** The battery runs low while it still covers an incident, so the advice is to
   send a guard to take over.
4. **Show the agent a new frame.** "Person in red jacket standing at the main gate" at 00:00 is no
   alert. Show the same person at 00:01, and it is.

## 3. Under the hood (1 minute)

- [`config/maple_yard.toml`](../config/maple_yard.toml): zones and limits. Change a number, and the
  alerts change.
- [`drone_agent/rules.py`](../drone_agent/rules.py): the alert rules, in plain Python.
- [`tests/test_agent.py`](../tests/test_agent.py): the examples from the assignment as tests.
- [The report](report.md): what was tried, what works, and what does not.
