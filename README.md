# Drone Security Analyst Agent

Watches drone video and telemetry, remembers what it saw, and raises security alerts.

Most video tools look at one frame at a time. This agent keeps a history card for every person and
vehicle, so it can say things that no single frame shows:

> **Red hatchback entered 3 times today, 20:20.**
> It entered at 18:05, 19:10 and 20:20. Its longest earlier stay was about 2 min.
> *Check the visitor list, or ask the driver why they keep coming back.*

![The dashboard: a map of the property, the camera view, the alerts and what the agent remembers](docs/dashboard.jpg)

**Live demo:** https://huggingface.co/spaces/krunalss/drone-security-agent

## Try it

```
pip install -r requirements.txt
python app.py
```

This opens the dashboard at http://127.0.0.1:7860. The same agent also works in the terminal:

```
python -m drone_agent run
python -m drone_agent show --object truck
python -m drone_agent ask "Did anyone try to break in?"
python -m drone_agent summary
python -m drone_agent changes
```

No key or GPU is needed. The AI answers to the examples are saved in `data/ai_answers.json`. For
answers to your own open questions, set `GROQ_API_KEY` ([free](https://console.groq.com)).

To run the tests: `pip install pytest`, then `pytest`.

## How it works

1. **Read.** Two feeds are played back in time order: video frames and drone telemetry. In the
   simulation, one sentence stands in for each frame.
2. **Remember.** Each person and vehicle is matched to a history card in SQLite, or gets a new one.
3. **Alert.** Fixed rules check the memory and the telemetry. Each alert says why it was raised,
   what the agent remembers about it, and what to do next.
4. **Index.** Every frame is stored with its time, place and objects, and with a vector that
   captures its meaning.
5. **Answer.** Exact questions are answered by SQLite. For open questions, the search by meaning
   finds the closest frames, and an AI model answers from them and names the ones it used.
