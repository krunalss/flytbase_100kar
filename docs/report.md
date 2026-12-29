# Report: how the agent thinks, and what was tried

## In short

- The agent watches a drone patrol, keeps a history card for every person and vehicle, and raises
  alerts that say why they were raised and what to do next.
- It runs on two patrols: three minutes of **real drone footage** with the drone's own telemetry,
  and two **simulated days** with a break-in attempt, a repeat visitor and a low battery.
- In the real clip it follows 11 vehicles and one person without a single wrong sighting, and
  finds 97% of the labelled vehicles and 99% of the labelled people.
- It runs free of charge: no paid model, no paid server, and no key needed to try it.

## The idea: a memory, not a list of detections

A detector says "truck" in every frame that shows a truck. An owner wants to know something else: is
this the truck from this morning, how often was it here, and is that normal?

So each sighting is matched to a **history card**. The card knows when the vehicle or person was first
and last seen, where, and how often it came in. The log and the alerts come from changes on these
cards. That gives three things that single frames cannot:

- **No repeats.** A parked truck is logged once, not in every frame.
- **Patterns.** "Red hatchback entered 3 times today."
- **Context in every alert.** Someone climbs the back fence at 00:03, and the alert adds: "Same person
  as an earlier alert: Person loitering at main gate, 00:01."

Cars and people are matched differently. A car keeps its colour and type, so it is remembered for
good. People change clothes, so the agent forgets how a person looks after 30 minutes.

## How a real picture becomes a log line

1. **Detect.** A model from Hugging Face draws a box around each person and vehicle.
2. **Put it on the map.** The drone's height and direction turn a box into a spot and a size in
   metres. A drain cover that looks like a car is 0.3 metres long, so it is dropped.
3. **Follow.** In the picture everything moves, because the drone moves. On the map a parked car stays
   put. So the tracker follows spots on the map, not boxes in the picture. What the detector misses for
   less than a second is filled in from the pictures before and after.
4. **Correct the GPS.** It was often more than a metre off. When all parked cars seem to shift by the
   same step, it was the GPS that moved. The agent uses them as landmarks and corrects everything else.
5. **Look once.** A vision model on Groq looks at each new person or vehicle one time, for "grey
   estate car" or "white shirt".
6. **Remember, log and check the rules.** From here on, real and simulated patrols are the same.

The drone lost sight of the person twice. Each time the memory recognised them by their white shirt,
and by how far someone can walk in that time. That is why the loitering alert at 09:21 is right.

## What was tried, and what was chosen

| Question | Tried or considered | Chosen | Why |
| --- | --- | --- | --- |
| Which footage? | EPFL Mini-drone: staged security scenes, but for research only | AU-AIR | It may be shown with credit for non-commercial use, and it has real telemetry for each frame |
| Which detector? | RT-DETRv2, trained on everyday photos: found 42% of the labelled vehicles and no people in 40 frames | TinyFormer-S, trained on drone pictures | Found 91% of the vehicles and 80% of the people in the same frames |
| How to follow things? | Spots on the map, straight from the GPS | The same, with parked cars as landmarks that correct the GPS | Without that, it counts 20 vehicles instead of 11 |
| Where to keep the memory? | A vector database | SQLite | Visits and times need exact answers. The vectors are in SQLite too, so it is one file |
| How to search by meaning? | Matching words: a right frame in the top 3 for 5 of 16 test questions | WordLlama, a 16 MB sentence model | 13 of 16, on a normal processor and without a download |
| Who reads a question? | An AI model that turns it into a search | Plain patterns first, AI for the rest | Counting questions get exact answers for free. A question that is only half understood goes to the search by meaning instead of getting a half-right answer |
| An agent framework? | LangGraph, CrewAI | Plain Python | One pipeline in a fixed order needs no framework, and every step can be tested |
| Where to run the demo? | A Docker Space, which needs a paid plan | A free Gradio Space with a page of its own | The same app also runs on a laptop |

### The map

No map of the car park came with the footage, so it is stitched from the video itself. Pictures that
show the same spot share details, such as the lines of the parking bays. Each shared detail gives an
equation, and the best solution of all of them puts 162 pictures in place, on average within 1.3
pixels. Each spot then gets the middle colour of all pictures that show it. The person and the passing
cars are gone, because they were never in one place for long.

### What went wrong on the way

- **The first map drifted.** Each picture was placed next to the one before, so small errors added
  up. Solving all pictures at once fixed that.
- **Lamp posts looked like people** from above. Their three spots are in the settings now. A larger
  property would learn such spots by itself, because a "person" who never moves is a thing.
- **The vision model called a silver car white,** although its history card said silver. Now it gets
  the facts together with the picture, and has to keep them.
- **Three visitors at once broke the page.** They shared one database connection. A test now reads from
  it in 16 threads.
- **The free GPU said no.** Hugging Face lends it to each visitor for two minutes a day, so trying the
  detector could fail. Now the processor of the Space takes over. It needs about half a second for a
  picture.
- **"Where was the drone at 09:19?" got a list of cars.** Trying 200 questions in a visitor's own words
  showed answers like that. Questions about the drone are now answered from its telemetry. A question
  that is only half understood goes to the search by meaning.
- **Two packages broke a clean installation.** One came out in a new version, and the tests on GitHub
  caught it before it reached the live demo. The other one is not ready for the newest Python. Both are
  settled in the requirements now, and the tests also run on Windows and Mac. The first run on a Mac
  found that the search returned equally close frames in another order there, which is fixed too.

## How well it works

Real footage, 162 frames, compared with the labels that come with the dataset:

| | Labelled | Found | Reported | Wrong |
| --- | --- | --- | --- | --- |
| People | 131 | 130 (99%) | 156 | 0 |
| Vehicles | 378 | 366 (97%) | 397 | 0 |

Ten of the twelve missed vehicles are cut off by the edge of the picture, and the other two labels are
empty. 44 of the reported sightings have no label. In each of them the person or the car is really
there, and the label is missing. This was checked by eye.

- The vision model described the 11 vehicles, the person and 13 whole pictures correctly, also checked
  by eye.
- Every rule, the memory, the search and both patrols are covered by automatic tests, which run on
  GitHub before anything reaches the live demo. They include the two examples from the assignment: the
  truck at the garage at 12:00, and the alert at midnight.

## What it cannot do yet

- **Identical cars.** Two white hatchbacks are told apart by where they stand. If one drives off and
  another one parks there, the agent takes it for the first. Number plates would solve this, but they
  are personal data, so they are left out on purpose.
- **One camera angle.** The step from picture to map needs a camera that looks straight down.
- **One clip.** The real footage covers three minutes at one place. The lookalike spots and the camera
  settings were found on the same clip, so the numbers above say little about other places.
- **Intentions.** The agent reports what it saw. "Loitering" means more than a minute in one place, not
  that somebody plans something.

## How it grows

The expensive step is the vision model, so the way to grow is to use it less. One frame a second for
three hours a day is 10,800 frames for each drone. At about 950 tokens a picture that would be 10
million tokens a day. This agent asks only about what is new: 27 requests for the 805 pictures of the
real clip.

Everything else keeps up with one frame a second. The detector needs about half a second for a picture,
even without a GPU. With the 11,000 frames of such a day in the index, taking in a frame takes 1 ms,
finding all truck events 7 ms, and a search by meaning 9 ms
([`measure_speed.py`](../scripts/measure_speed.py)). With 100,000 frames both searches take ten times as
long, which is still less than 0.1 seconds.

- **More drones:** one pipeline for each drone, and one queue in front of the vision model.
- **More writing at the same time:** PostgreSQL instead of SQLite, with pgvector for the vectors. Only
  `store.py` and `search.py` talk to the database.
- **More history:** keep pictures for some weeks and the index for longer. In the index a frame takes
  about 5 kilobytes, so a year of the patrols above is about 20 gigabytes for each drone.
- **More properties:** one settings file each. No code changes for a new gate or a new night time.

## How AI was used

- **To build it.** Krunal set the goal and the style, and decided on the footage, the models, the
  search by meaning and the hosting. Claude, an AI model by Anthropic, proposed the options, and wrote
  the code, the tests and these documents.
- **Inside it.** A detector from Hugging Face finds people and vehicles. `qwen/qwen3.8-27b` on Groq
  describes them. `openai/gpt-oss-120b` on Groq writes the summary and answers open questions. When its
  free limit is used up, the smaller `gpt-oss-20b` takes over. Both only get facts from the index, and
  an answer that names a time or a frame it was not given is thrown away.

## What would come next

1. Learn lookalike spots by itself, and ask the owner once: "Is this a lamp post?"
2. Send the drone: an alert could move it closer for a better look, or keep it at the gate.
3. Learn what is normal for each hour from weeks of patrols, instead of fixed limits.
