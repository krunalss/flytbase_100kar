# Drone Security Analyst Agent

Watches drone video and telemetry, remembers what it saw, and raises security alerts.

The core agent is in place. It reads a simulated two-day patrol (one sentence per video frame,
plus GPS, altitude and battery), keeps a history card for each person and vehicle, and stores
every frame in a SQLite index. The AI summary, search by meaning and dashboard come next.

```
pip install pytest
pytest
```
