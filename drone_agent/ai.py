"""Talks to the language models on Groq.

Every answer can be saved in data/ai_answers.json. A saved answer is reused, so anyone can
run the project and see the real AI results without a key.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .settings import ROOT

URL = "https://api.groq.com/openai/v1/chat/completions"
WRITER = "openai/gpt-oss-120b"  # writes the summary and the answers to open questions
VISION = "qwen/qwen3.8-27b"  # describes real video frames
SAVED_ANSWERS = ROOT / "data" / "ai_answers.json"

# Little or no thinking is enough for these small jobs, and it saves the free limit.
OPTIONS = {WRITER: {"reasoning_effort": "low"}, VISION: {"reasoning_effort": "none"}}


class AIUnavailable(Exception):
    """No key, no connection, or the free limit is used up. Callers fall back to plain code."""


class Groq:
    """With `record`, new answers are saved, and a used-up limit means waiting, not giving up."""

    def __init__(self, key: str | None = None, saved: Path = SAVED_ANSWERS, record: bool = False):
        self.key = key or os.environ.get("GROQ_API_KEY")
        self.saved = saved
        self.record = record
        self.answers: dict[str, str] = (
            json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
        )

    def ask(self, instructions: str, content: str | list, *, model: str = WRITER, **options) -> str:
        """One question, one answer. `content` is text, or a list of text and image parts."""
        request = {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": content},
            ],
            "temperature": 0,
            **OPTIONS[model],
            **options,
        }
        body = json.dumps(request, sort_keys=True)
        name = hashlib.sha256(body.encode()).hexdigest()[:16]
        if name not in self.answers:
            self.answers[name] = self._send(body)
            if self.record:
                text = json.dumps(self.answers, indent=1, ensure_ascii=False, sort_keys=True)
                self.saved.write_text(text + "\n", encoding="utf-8")
        return self.answers[name]

    def ask_json(self, instructions: str, content: str | list, **options) -> dict:
        reply = self.ask(instructions, content, response_format={"type": "json_object"}, **options)
        try:
            answer = json.loads(reply)
        except json.JSONDecodeError as error:
            raise AIUnavailable("The model did not return valid JSON") from error
        if not isinstance(answer, dict):
            raise AIUnavailable("The model did not return a JSON object")
        return answer

    def _send(self, body: str) -> str:
        if not self.key:
            raise AIUnavailable("GROQ_API_KEY is not set")
        request = urllib.request.Request(
            URL,
            body.encode(),
            {
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
                "User-Agent": "drone-security-agent/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                reply = json.load(response)
            return _plain(reply["choices"][0]["message"]["content"])
        except urllib.error.HTTPError as error:
            wait = float(error.headers.get("Retry-After") or 0)
            if error.code == 429 and self.record and 0 < wait <= 90:
                time.sleep(wait + 1)
                return self._send(body)
            raise AIUnavailable(f"Groq did not answer: {error}") from error
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as error:
            raise AIUnavailable(f"Groq did not answer: {error}") from error


def _plain(text: str) -> str:
    """Swap the typographic characters that models like for the ones on a keyboard."""
    for fancy, simple in {"\u2011": "-", "\u202f": " ", " \u2014 ": ", ", "\u2019": "'"}.items():
        text = text.replace(fancy, simple)
    return text.strip()
