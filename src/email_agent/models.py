"""Request, email and report models shared by the agent, the API, the CLI and the UI."""

from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field, computed_field, field_validator

EmailType = Literal["auto", "cold-outreach", "follow-up", "job-application", "request",
                    "meeting", "thank-you", "apology", "announcement", "reply"]
Tone = Literal["formal", "friendly", "persuasive", "apologetic", "concise"]
Length = Literal["short", "medium", "long"]

# Words in the body (greeting and sign-off excluded): what busy readers actually read.
LENGTH_RANGES: dict[str, tuple[int, int]] = {
    "short": (50, 120),
    "medium": (120, 220),
    "long": (220, 350),
}


class EmailRequest(BaseModel):
    purpose: str = Field(min_length=3, max_length=500,
                         description="What the email should achieve, in a sentence")
    points: list[str] = Field(default_factory=list, max_length=10,
                              description="Key points the email must cover")
    email_type: EmailType = "auto"
    recipient_name: str = Field(default="", max_length=80)
    recipient_role: str = Field(default="", max_length=120,
                                description="e.g. hiring manager, client, my manager")
    sender_name: str = Field(default="", max_length=80)
    sender_role: str = Field(default="", max_length=120)
    tone: Tone = "friendly"
    length: Length = "medium"
    variations: int = Field(default=2, ge=1, le=3)
    reply_to: str = Field(default="", max_length=6000,
                          description="The email being answered, for replies")
    review: bool = True

    @field_validator("purpose", "recipient_name", "recipient_role", "sender_name",
                     "sender_role", "reply_to")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("points")
    @classmethod
    def _clean_points(cls, value: list[str]) -> list[str]:
        return [p.strip().lstrip("-•* ").strip() for p in value if p.strip().lstrip("-•* ")]


class Check(BaseModel):
    name: str
    passed: bool
    mandatory: bool = True
    detail: str = ""
    points: int = 0
    max_points: int = 0

    @computed_field
    @property
    def status(self) -> str:
        if self.passed:
            return "Passed"
        return "Failed" if self.mandatory else "Warning"


class EditorReview(BaseModel):
    score: int | None = None  # 1-10, the average of the criteria
    criteria: dict[str, int] = Field(default_factory=dict)
    summary: str = ""
    note: str = ""  # why there is no score, when the review failed


class EmailReport(BaseModel):
    score: int
    passed: bool
    explanation: str
    checks: list[Check]
    words: int
    min_words: int
    max_words: int
    points_covered: list[str] = Field(default_factory=list)
    points_missing: list[str] = Field(default_factory=list)
    editor_draft: EditorReview | None = None
    editor_final: EditorReview | None = None
    revised: bool = False
    revision_note: str = ""

    @computed_field
    @property
    def failed_checks(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed and c.mandatory]

    @computed_field
    @property
    def warnings(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed and not c.mandatory]


class Email(BaseModel):
    approach: str
    subject: str
    subject_alternatives: list[str] = Field(default_factory=list)
    greeting: str
    body: str
    sign_off: str
    report: EmailReport | None = None

    @computed_field
    @property
    def text(self) -> str:
        """Greeting, body and sign-off: exactly what goes in the message box."""
        return f"{self.greeting}\n\n{self.body}\n\n{self.sign_off}".strip()

    @computed_field
    @property
    def full_text(self) -> str:
        return f"Subject: {self.subject}\n\n{self.text}"

    @computed_field
    @property
    def word_count(self) -> int:
        return len(self.body.split())

    @computed_field
    @property
    def mailto(self) -> str:
        """Opens the user's email app with subject and body filled in."""
        return f"mailto:?subject={quote(self.subject)}&body={quote(self.text)}"


class EmailSet(BaseModel):
    request: EmailRequest
    emails: list[Email]
    email_type: str = ""
    provider: str = ""
    distinct: bool = True
    similarity: float = 0.0

    @computed_field
    @property
    def best(self) -> int:
        scores = [e.report.score if e.report else 0 for e in self.emails]
        return scores.index(max(scores)) if scores else 0
