"""The commands from the README."""

import sqlite3
import sys

import pytest

from drone_agent import __main__ as command_line


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(command_line, "ROOT", tmp_path)

    def run(*words: str) -> str:
        monkeypatch.setattr(sys, "argv", ["drone_agent", *words])
        command_line.main()
        return capsys.readouterr().out

    return run


def test_run_prints_the_log_and_the_alerts_and_saves_the_index(run, tmp_path):
    printed = run("run")
    assert "LOG    Blue Ford F150 spotted at garage, 12:00." in printed
    assert "ALERT  Person loitering at main gate, 00:01. [high]" in printed
    index = sqlite3.connect(tmp_path / "output" / "simulated.db")
    assert index.execute("SELECT COUNT(*) FROM frames").fetchone() == (44,)


def test_show_searches_by_object_and_by_time(run):
    assert run("show", "--object", "truck").endswith("6 frames\n")
    at_midnight = run("show", "--hours", "23:45", "00:15")
    assert "Person in dark hoodie climbing over the back fence" in at_midnight
    assert "truck" not in at_midnight


def test_questions_changes_and_the_other_patrol(run):
    assert run("ask", "How many people were there?").startswith("10 people")
    assert run("changes").startswith("Compared with 21 Dec: New: Blue Ford F150")
    assert "blue lorry" in run("--patrol", "real", "show", "--object", "truck").lower()
