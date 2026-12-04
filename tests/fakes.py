"""A configurable fake LLM that answers every agent role, sometimes badly on purpose.

It reads the "between X and Y words" instruction from each prompt, so length handling is
tested against what the agent actually asked for, and it echoes the brief's key points so
coverage checks run on real words.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Callable

from email_agent.llm.base import LLMError, Message
from email_agent.prompts import EDITOR_CRITERIA

_RANGE_RE = re.compile(r"between\s+(\d+)\s+and\s+(\d+)\s+words")
_SYLLABLES = "ka lo mi ne ru ta si vo pe du ra ze no li ba fe go hu jo ki ma ni po".split()

POINTS = ["Cloud costs are over budget this quarter",
          "I prepared two options to reduce spending",
          "I am free Tuesday or Thursday afternoon"]
SUBJECT = "Q3 cloud budget: two options to review"
ASK = "Could we meet on Tuesday or Thursday afternoon to decide?"


def filler(n_words: int, seed: int) -> str:
    rng = random.Random(seed)
    sentences, count = [], 0
    while count < n_words:
        size = min(10, max(4, n_words - count))
        words = ["".join(rng.choice(_SYLLABLES) for _ in range(3)) for _ in range(size)]
        sentences.append(words[0].capitalize() + " " + " ".join(words[1:]) + ".")
        count += size
    return " ".join(sentences)


def body_text(n_words: int, seed: int, points: list[str] | None = None,
              ask: str = ASK) -> str:
    """Opening, the key points, filler to reach n_words, and the closing ask."""
    points = POINTS if points is None else points
    head = " ".join(p + "." for p in points)
    used = len(head.split()) + len(ask.split())
    rest = max(n_words - used, 4)
    chunks = [filler(min(45, rest - done), seed + done) for done in range(0, rest, 45)]
    paragraphs = ([head] if head else []) + chunks + [ask]
    return "\n\n".join(p for p in paragraphs if p)


def written(n_words: int, seed: int, **kwargs: object) -> str:
    return f"Subject: {SUBJECT}\n\n" + body_text(n_words, seed, **kwargs)


def plan_json(n: int) -> str:
    return json.dumps({
        "type": "meeting",
        "approaches": [{"approach": f"Approach {i}: a distinct way in",
                        "subjects": [SUBJECT, f"Budget options {i} for this week",
                                     "URGENT!!! READ NOW"]} for i in range(n)],
    })


class FakeLLM:
    name = "fake"

    def __init__(
        self,
        *,
        writer: Callable[[int, int, int], str] | None = None,
        planner: list[str] | None = None,
        obey_resize: bool = True,
        critic: dict | str | None = None,
        final_critic: dict | str | None = None,
        reviser: Callable[[str, str], str] | None = None,
    ) -> None:
        self.writer = writer
        self.planner = planner
        self.obey_resize = obey_resize
        self.critic = critic
        self.final_critic = final_critic
        self.reviser = reviser
        self.calls: list[tuple[str, str, str, dict]] = []
        self._seed = 0

    def roles(self) -> list[str]:
        return [c[0] for c in self.calls]

    def chat(self, messages: list[Message], *, temperature: float = 0.7,
             max_tokens: int = 2048, json_mode: bool = False) -> str:
        system, user = messages[0].content, messages[1].content
        role = system.splitlines()[0].removeprefix("ROLE: ").strip()
        self.calls.append((role, system, user, {"json_mode": json_mode,
                                                "max_tokens": max_tokens}))
        self._seed += 1
        return getattr(self, f"_{role}")(system, user)

    @staticmethod
    def _range(system: str) -> tuple[int, int]:
        lo, hi = map(int, _RANGE_RE.search(system).groups())
        return lo, hi

    def _planner(self, system: str, user: str) -> str:
        if self.planner:
            return self.planner.pop(0)
        return plan_json(int(re.search(r"Plan (\d+) different", system).group(1)))

    def _writer(self, system: str, user: str) -> str:
        lo, hi = self._range(system)
        if self.writer:
            return self.writer(lo, hi, self._seed)
        return written((lo + hi) // 2, self._seed)

    def _points(self, system: str, user: str) -> str:
        missing = re.findall(r"^- (.+)$", system, flags=re.MULTILINE)
        return " ".join(m + "." for m in missing)

    def _extender(self, system: str, user: str) -> str:
        if not self.obey_resize:
            return user.split("Email body:\n", 1)[-1]  # repeats the email: rejected
        lo, hi = self._range(system)
        return filler((lo + hi) // 2, self._seed + 50)

    def _condenser(self, system: str, user: str) -> str:
        if not self.obey_resize:
            return user + "\n\n" + user  # makes it worse: rejected
        lo, hi = self._range(system)
        return body_text((lo + hi) // 2, self._seed)

    def _critic(self, system: str, user: str) -> str:
        first = sum(1 for c in self.calls if c[0] == "critic") == 1
        reply = self.critic if first else self.final_critic
        if reply is None:
            value = 6 if first else 8
            reply = {"criteria": {k: value for k in EDITOR_CRITERIA},
                     "summary": "clear but the ask could be more specific",
                     "fixes": ["Make the request in the last paragraph more specific"]
                     if first else []}
        return reply if isinstance(reply, str) else json.dumps(reply)

    def _reviser(self, system: str, user: str) -> str:
        if self.reviser is not None:
            return self.reviser(system, user)
        lo, hi = self._range(system)
        return body_text((lo + hi) // 2, self._seed + 100)


class BrokenLLM:
    """Fails on one role, answers like FakeLLM otherwise."""

    name = "broken"

    def __init__(self, fail_role: str, **kwargs: object) -> None:
        self.inner = FakeLLM(**kwargs)
        self.fail_role = fail_role

    def chat(self, messages: list[Message], **kwargs: object) -> str:
        role = messages[0].content.splitlines()[0].removeprefix("ROLE: ").strip()
        if role == self.fail_role:
            raise LLMError(f"simulated {role} failure")
        return self.inner.chat(messages, **kwargs)
