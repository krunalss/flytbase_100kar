"""The Groq client: saved answers, and what happens without a key."""

import io
import json
import urllib.error

import pytest

from drone_agent import ai
from drone_agent.ai import AIUnavailable, Groq


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


def reply(text):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}}]}).encode())


def test_without_a_key_it_says_so(tmp_path):
    with pytest.raises(AIUnavailable, match="GROQ_API_KEY"):
        Groq(saved=tmp_path / "answers.json").ask("Be brief.", "Hello")


def test_saved_answer_is_reused_without_a_key(tmp_path, monkeypatch):
    file = tmp_path / "answers.json"
    monkeypatch.setattr(
        ai.urllib.request, "urlopen", lambda *args, **kwargs: reply("Hi\u202fthere\u200b")
    )
    assert Groq("key", saved=file, record=True).ask("Be brief.", "Hello") == "Hi there"
    assert Groq(saved=file).ask("Be brief.", "Hello") == "Hi there"
    with pytest.raises(AIUnavailable):
        Groq(saved=file).ask("Be brief.", "Another question")


def test_used_up_limit_becomes_a_clear_error(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise urllib.error.HTTPError(ai.URL, 429, "Too Many Requests", {"Retry-After": "5"}, None)

    monkeypatch.setattr(ai.urllib.request, "urlopen", refuse)
    with pytest.raises(AIUnavailable, match="429"):
        Groq("key", saved=tmp_path / "answers.json").ask("Be brief.", "Hello")


def test_a_second_model_takes_over_when_the_limit_is_used_up(tmp_path, monkeypatch):
    def only_the_spare_one(call, **kwargs):
        if json.loads(call.data)["model"] == ai.WRITER:
            raise urllib.error.HTTPError(ai.URL, 429, "Too Many Requests", {}, None)
        return reply("Hi there")

    monkeypatch.setattr(ai.urllib.request, "urlopen", only_the_spare_one)
    assert Groq("key", saved=tmp_path / "answers.json").ask("Be brief.", "Hello") == "Hi there"


def test_broken_json_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(ai.urllib.request, "urlopen", lambda *args, **kwargs: reply("not json"))
    with pytest.raises(AIUnavailable, match="JSON"):
        Groq("key", saved=tmp_path / "answers.json").ask_json("Be brief.", "Hello")
