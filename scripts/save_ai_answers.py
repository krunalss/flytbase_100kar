"""Asks Groq for the summary and the example questions, and saves the answers in the repo.

    GROQ_API_KEY=... python scripts/save_ai_answers.py

The answers go to data/ai_answers.json. With that file, the project shows real AI results to
anyone, without a key. Run it again after a change to the prompts or the data.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drone_agent.ai import Groq
from drone_agent.changes import whole_day
from drone_agent.patrols import PATROLS
from drone_agent.questions import Analyst
from drone_agent.search import FrameSearch, load_embedder
from drone_agent.store import Store
from drone_agent.summary import summarise


def main() -> None:
    ai = Groq(record=True)
    for patrol in PATROLS.values():
        store = Store()
        for _ in patrol.watch(store):
            pass
        search = FrameSearch(store, load_embedder())
        search.index_new_frames()
        analyst = Analyst(patrol.settings, store, search, ai)

        print(f"== {patrol.title}")
        periods = [{}] + [whole_day(day) for day in store.days()]
        for between in periods:
            summary = summarise(store, patrol.settings.property_name, ai, **between)
            print(f"[{summary.written_by}] {summary.text}")
        for question in patrol.questions:
            answer = analyst.ask(question)
            print(f"\n{question}\n[{answer.written_by}] {answer.text}")


if __name__ == "__main__":
    main()
