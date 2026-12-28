# Feature spec and architecture

## Feature spec

A docked drone films the same property every day, but nobody has time to watch the footage. This
agent watches it, remembers who and what it saw, and tells the owner straight away when something
needs attention.

**Value to the property owner**

- Alerts arrive while the event is still happening. Each one says why it was raised and what to do.
- Past footage becomes searchable. "Show all truck events" takes a second instead of hours of replay.
- The agent notices patterns that one frame cannot show, such as the same truck entering twice.

**Key requirements**

1. **See and log.** For every frame, record the time, the drone's position, the zone, the objects and
   what they do. Example: "Blue Ford F150 spotted at garage, 12:00."
2. **Alert with evidence.** Check every frame against clear written rules as it arrives. Every alert
   links to the frames behind it. Example: "Person loitering at main gate, 00:01."
3. **Remember and answer.** Keep context across the whole video, search it by time, object or
   meaning, sum it up in one sentence, and answer follow-up questions with the frames as evidence.

**The original idea: property memory.** Most detectors treat each frame as new. This agent keeps a
history card for each person and vehicle: first seen, last seen, places and visits.

**Out of scope:** flying a real drone, recognising faces, reading number plates, calling the police.

### The alert rules

| Rule | Raised when | Severity |
| --- | --- | --- |
| Loitering | A person stays in one zone for 60 seconds at night (22:00 to 05:00). A zone can also have a limit by day, such as the car park | High at night, medium by day |
| Perimeter breach | A person is at the fence, at any hour | High |
| After-hours vehicle | A vehicle is at the gate or garage at night | Medium |
| Repeat visitor | The same vehicle enters three or more times in a day | Low |
| Drone safety | The battery is below 20%, or the drone is too high or outside its area | High |
| Drone safety | The drone is less than 5 metres from being right above a person | Medium |

One incident gives one alert, which grows while the incident goes on. Staff such as the security
guard raise no alert. All limits, zones and names are in one settings file for each property, in
[`config/`](../config).

## Architecture

```mermaid
flowchart LR
  P[Drone pictures] --> D[Detector<br/>people and vehicles]
  T[Drone telemetry<br/>place, height, direction] --> K
  D --> K[Tracker<br/>spots on the map]
  K --> A[Agent]
  P --> V[Vision model on Groq<br/>one look at each new thing]
  V --> A
  S[Simulated frames<br/>one sentence each] --> A
  T --> A
  A --> M[(SQLite<br/>frames, history cards,<br/>events, alerts, vectors)]
  M <--> R[Alert rules]
  M --> Q[Questions<br/>SQL first, then meaning]
  M --> B[Summary]
  Q --> W[Dashboard]
  B --> W
  M --> W
```

| Part | File | What it does |
| --- | --- | --- |
| Feeds | [`feeds.py`](../drone_agent/feeds.py) | Plays frames and telemetry back in time order |
| Parser | [`parser.py`](../drone_agent/parser.py) | Finds the people and vehicles in a sentence of the simulation |
| Detector | [`detector.py`](../drone_agent/detector.py) | Finds them in a real picture |
| Ground view | [`camera.py`](../drone_agent/camera.py) | Turns a box in the picture into a spot and a size in metres |
| Tracker | [`tracker.py`](../drone_agent/tracker.py) | Follows each of them from picture to picture |
| Looks | [`vision.py`](../drone_agent/vision.py) | Asks the vision model for colour, type or clothes |
| Agent | [`agent.py`](../drone_agent/agent.py) | Takes one frame or reading at a time, and calls memory and rules |
| Memory | [`memory.py`](../drone_agent/memory.py) | Matches each sighting to a history card, and logs what is new |
| Rules | [`rules.py`](../drone_agent/rules.py) | Raises the alerts |
| Store | [`store.py`](../drone_agent/store.py) | The SQLite index, searchable by time, place, object and word |
| Search | [`search.py`](../drone_agent/search.py) | Finds frames by meaning |
| Questions | [`query.py`](../drone_agent/query.py), [`questions.py`](../drone_agent/questions.py) | Reads a question and answers it |
| Summary | [`summary.py`](../drone_agent/summary.py) | One sentence about the video, or about one day |
| Dashboard | [`app.py`](../app.py), [`dashboard/`](../dashboard) | The web page and its server |

Two decisions shape everything:

- **Alerts never depend on an AI text.** Rules read facts: who, where, since when. The same input
  always gives the same alerts, also when the AI service is slow or down.
- **The expensive model sees only what is new.** The detector looks at every picture. The vision
  model looks once at each new person or vehicle. In the real clip that is 27 requests for 805
  pictures.
