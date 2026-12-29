# Drone Security Analyst Agent

An AI agent that watches drone footage of a property, remembers every person and vehicle, raises
alerts, and answers questions about the video.

**Live demo: https://huggingface.co/spaces/krunalss/drone-security-agent**
(asleep after two quiet days; opening it wakes it up in a minute or two)

![The dashboard: the drone's picture with a box around each car and person, a map of the property, and the alerts](docs/dashboard.jpg)

Most video tools look at one frame at a time. This agent keeps a history card for each person and
vehicle, so it can say things that no single frame shows:

> **Person climbing back fence, 00:03.**
> *From memory:* Same person as an earlier alert: Person loitering at main gate, 00:01.
> *Do next:* Send a guard to the back fence now and follow the person with the drone.

It comes with two patrols, each in its own tab:

- **Real drone footage.** Three minutes above an office car park, with the drone's own telemetry. The
  agent finds the cars and the person by itself, follows them on a map that is stitched from the same
  video, and notices that someone walks around the parked cars for more than a minute.
- **Simulated patrol.** Two days at a made-up property, for the events that real footage rarely has: a
  break-in attempt at midnight, a car that keeps coming back, a van at night, and a low battery.

![The simulated patrol: a person climbs the back fence at night, and the alert knows them from the main gate](docs/simulated.jpg)

## Try it

```
pip install -r requirements.txt
python app.py
```

This opens the dashboard at http://127.0.0.1:7860. No key or GPU is needed. The AI answers to the
example questions are saved in `data/ai_answers.json`. For answers to your own open questions, set
`GROQ_API_KEY` ([free](https://console.groq.com)). To use the detector on your own pictures, also
install `requirements-detector.txt`.

Python 3.11, 3.12 or 3.13 is best. On newer versions the search matches words instead of meaning,
because the package behind it is not ready for them yet.

The same agent works in the terminal:

```
python -m drone_agent run                                    # watch the patrol: log and alerts
python -m drone_agent show --object truck                    # search the frame index by object
python -m drone_agent show --hours 23:45 00:15               # or by time
python -m drone_agent ask "What objects were in the video?"
python -m drone_agent summary                                # the video in one sentence
python -m drone_agent changes                                # what is new since the day before
python -m drone_agent --patrol real run                      # any of these on the real footage
```

To run the tests: `pip install pytest`, then `pytest`.

## How it works

1. **See.** A detector finds people and vehicles in each picture, and a tracker follows them on the
   map. In the simulation, one sentence stands in for each picture.
2. **Remember.** Each person and vehicle is matched to a history card in SQLite, or gets a new one.
3. **Alert.** Fixed rules check the memory and the telemetry. Each alert says why it was raised, what
   the agent remembers about it, and what to do next.
4. **Index.** Every frame is stored with its time, place and objects, and with a vector that captures
   its meaning.
5. **Answer.** SQLite answers exact questions. For open questions, the search by meaning finds the
   closest frames, and an AI model answers from them and names the ones it used.

## Read more

- [Feature spec and architecture](docs/spec.md)
- [Report](docs/report.md): how the agent thinks, what was tried, how well it works, and how AI was used
- [Walkthrough](docs/walkthrough.md): the demo in five minutes

| Folder | What is in it |
| --- | --- |
| `drone_agent/` | The agent. Start with `agent.py`, `memory.py` and `rules.py` |
| `dashboard/`, `app.py` | The web page and its server |
| `config/` | Zones, limits and names, one file for each property |
| `data/` | The two patrols and the saved AI answers |
| `scripts/` | How the two patrols, the map and the saved answers were made, and a speed test |
| `tests/` | What the agent must do, as readable examples |

## Credits

- **Footage:** AU-AIR, by Ilker Bozcan and Erdal Kayacan: "AU-AIR: A Multi-modal Unmanned Aerial Vehicle
  Dataset for Low Altitude Traffic Surveillance", ICRA 2020
  ([website](https://bozcani.github.io/auairdataset)). The pictures in `data/auair/` and the map made
  from them are for non-commercial use only.
- **Detector:** [TinyFormer-S by LibreYOLO](https://huggingface.co/LibreYOLO/LibreTinyFormers-visdrone),
  trained on VisDrone. Apache 2.0 and DINOv3 License. Built with DINOv3.
- **Search by meaning:** [WordLlama](https://github.com/dleemiller/WordLlama), MIT.
- **Descriptions and answers:** Qwen 3.8 and GPT-OSS, on [Groq](https://groq.com).
- **Code, tests and documents:** written with Claude, an AI model by Anthropic. The
  [report](docs/report.md#how-ai-was-used) says who did what.
