"""The command line.

python -m drone_agent run                          watch the patrol, print the log and alerts
python -m drone_agent show --object truck          search the index by object, colour or zone
python -m drone_agent show --hours 23:45 00:15     search it by time, or with --day by day
python -m drone_agent ask "Who was at the gate at midnight?"
python -m drone_agent summary                      the video in one sentence
python -m drone_agent changes                      what is new compared with the day before
"""

from __future__ import annotations

import argparse
from datetime import date, time
from pathlib import Path

from .ai import Groq
from .changes import compare, whole_day
from .models import Frame
from .patrols import PATROLS, Patrol
from .questions import Analyst
from .search import FrameSearch, load_embedder
from .settings import ROOT
from .store import Store
from .summary import summarise
from .wording import count_of, day_of


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m drone_agent",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--patrol", choices=PATROLS, default="simulated")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    show = commands.add_parser("show")
    for name in ("object", "colour", "zone", "words"):
        show.add_argument(f"--{name}")
    show.add_argument("--day", type=date.fromisoformat, help="such as 2026-12-22")
    hours = {"nargs": 2, "type": time.fromisoformat, "metavar": ("FROM", "TO")}
    show.add_argument("--hours", help="such as 23:45 00:15", **hours)
    commands.add_parser("ask").add_argument("question")
    commands.add_parser("summary")
    commands.add_parser("changes")
    args = parser.parse_args()

    patrol = PATROLS[args.patrol]
    if args.command == "run":
        run(patrol, ROOT / "output" / f"{args.patrol}.db")
        return
    store = patrol.index()
    if args.command == "show":
        show_frames(store, args)
    elif args.command == "ask":
        ask(patrol, store, args.question)
    elif args.command == "summary":
        print(summarise(store, patrol.settings.property_name, Groq()).text)
    elif args.command == "changes":
        print(compare(store, store.days()[-1]).text)


def run(patrol: Patrol, path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    store = Store(path)
    for result in patrol.watch(store):
        if isinstance(result.source, Frame):
            frame = result.source
            print(f"{frame.time:%d %b %H:%M:%S}  frame {frame.id:<4} {frame.description}")
        for event in result.events:
            print(f"{'':17}LOG    {event.text}")
        for alert in result.alerts:
            print(f"{'':17}ALERT  {alert.text} [{alert.severity}]")
            print(f"{'':24}Why: {alert.reason}")
            if alert.context:
                print(f"{'':24}Memory: {alert.context}")
            print(f"{'':24}Do: {alert.recommendation}")
    print(f"\n{len(store.frames())} frames indexed in {path}")


def show_frames(store: Store, args: argparse.Namespace) -> None:
    filters = {name: getattr(args, name) for name in ("object", "colour", "zone", "words", "hours")}
    if args.day:
        filters |= whole_day(args.day)
    frames = store.frames(**filters)
    for frame in frames:
        when = f"{day_of(frame['time'])} {frame['time'][11:]}"
        print(f"frame {frame['id']:<4} {when}  {frame['zone']:<12} {frame['description']}")
    print(count_of(len(frames), "frame"))


def ask(patrol: Patrol, store: Store, question: str) -> None:
    search = FrameSearch(store, load_embedder())
    search.index_new_frames()
    answer = Analyst(patrol.settings, store, search, Groq()).ask(question)
    print(answer.text)
    if answer.frames:
        print(f"Frames: {', '.join(map(str, answer.frames))}")


if __name__ == "__main__":
    main()
