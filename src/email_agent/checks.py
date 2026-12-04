"""Deterministic checks for an email, and the score built from them.

Required checks catch things that make an email unsendable or embarrassing (a leftover
"[Your Name]", a missing key point, Markdown symbols); they are worth 10 points.
Recommended checks are best practice and worth 5. The score blends these measured points
with the editor's criteria and is explained in plain words.
"""

from __future__ import annotations

import re

from email_agent import text as tx
from email_agent.models import LENGTH_RANGES, Check, EditorReview, Email, EmailReport, EmailRequest

REQUIRED_POINTS = 10
RECOMMENDED_POINTS = 5
CHECKS_WEIGHT = 0.7  # share of the score from measured checks; the rest is the editor
CAP_WITH_PROBLEMS = 89  # never 100 while something is still wrong
POINT_COVERED = 0.5  # share of a key point's words that must appear in the email
SUBJECT_MAX_CHARS = 60
SUBJECT_WORDS = (3, 10)
MAX_PARAGRAPH_WORDS = 90
MAX_SENTENCE_WORDS = 28

REPLACEMENTS = (  # clichés with a plain, equally polite version
    (re.compile(r"\s*,?\s*at your earliest convenience", re.IGNORECASE), ""),
    (re.compile(r"\bplease (?:do not|don't) hesitate to\b", re.IGNORECASE), "please"),
    (re.compile(r"\bthank you in advance\b", re.IGNORECASE), "thank you"),
)


def replace_cliches(body: str) -> str:
    for pattern, plain in REPLACEMENTS:
        body = pattern.sub(plain, body)
    return body


CLICHES = (
    "i hope this email finds you well", "i hope this message finds you well",
    "i hope you are doing well", "i hope you're doing well", "i am writing to",
    "i'm writing to", "please do not hesitate", "please don't hesitate",
    "at your earliest convenience", "per my last email", "as per my last email",
    "just checking in", "just touching base", "touch base", "circle back",
    "i wanted to reach out", "thank you in advance",
)
SPAM_WORDS = ("act now", "100% free", "risk-free", "guaranteed", "click here", "limited time",
              "urgent!!!", "winner", "cash bonus", "no obligation", "buy now", "!!!")
_ASK_RE = re.compile(
    r"\?|\b(could you|would you|can you|please|let me know|i'd (?:love|like|appreciate)|"
    r"i would (?:love|like|appreciate)|are you (?:free|available)|would it be possible|"
    r"looking forward|reply|confirm|schedule|book|send me|share)\b", re.IGNORECASE)
_CLAIM_RES = [re.compile(p, re.IGNORECASE) for p in (
    r"\b\d+(?:\.\d+)?\s?(?:%|percent\b)",
    r"\b(?:studies|research|surveys?|reports?|statistics) (?:show|shows|found|suggests?)\b",
    r"\bexperts (?:say|agree|believe)\b",
)]
_MARKDOWN_RE = re.compile(r"\*\*|__|^#{1,6}\s|\]\(|`", re.MULTILINE)
_INFORMAL_RE = re.compile(r"\b(hey|gonna|wanna|gotta|cool|awesome|btw|asap|lol|yeah)\b|!{2,}",
                          re.IGNORECASE)


def find_cliches(body: str) -> list[str]:
    lower = body.lower().replace("’", "'")
    return [c for c in CLICHES if c in lower]


def find_spam(text: str) -> list[str]:
    lower = text.lower()
    return [w for w in SPAM_WORDS if w in lower]


def find_claims(body: str, source: str = "") -> list[str]:
    """Statistics the model may have made up. A figure from the user's own input is fine."""
    claims = []
    for paragraph in tx.paragraphs(body):
        for sentence in tx.split_sentences(paragraph):
            if not any(rx.search(sentence) for rx in _CLAIM_RES):
                continue
            numbers = re.findall(r"\d+(?:\.\d+)?", sentence)
            if source and numbers and all(n in source for n in numbers):
                continue
            claims.append(sentence)
    return claims


def has_ask(body: str) -> bool:
    paras = tx.paragraphs(body)
    return bool(paras) and bool(_ASK_RE.search(" ".join(paras[-2:])))


CLOSERS = {
    "cold-outreach": "Would you be open to a short call next week?",
    "follow-up": "Could you let me know where things stand?",
    "job-application": "I would welcome the chance to discuss how I can contribute to your team.",
    "request": "Could you let me know if this works for you?",
    "meeting": "Could you let me know which time suits you best?",
    "thank-you": "Looking forward to staying in touch.",
    "apology": "Please let me know if there is anything else I can do.",
    "announcement": "Please reply if you have any questions.",
    "reply": "Let me know if you need anything else before then.",
}
PADDING = (
    "Thank you for your time and for considering this.",
    "Happy to share more details if that would be useful.",
    "If anything is unclear, I am glad to walk you through it.",
    "Thanks again, and I look forward to hearing from you.",
)


def ensure_ask(body: str, email_type: str) -> str:
    """Small models sometimes end without asking for anything; add a closing request."""
    if not body.strip() or has_ask(body):
        return body
    closer = CLOSERS.get(email_type, CLOSERS["request"])
    return f"{body.rstrip()}\n\n{closer}"


def pad_to_minimum(body: str, minimum: int) -> str:
    """Last resort when the model will not write more: add short, true courtesy lines
    before the closing request until the body reaches the minimum."""
    paras = tx.paragraphs(body)
    if not paras:
        return body
    lower = body.lower()
    for line in PADDING:
        if tx.count_words("\n\n".join(paras)) >= minimum:
            break
        if line.lower()[:20] in lower:
            continue
        if len(paras) == 1:  # keep the content first, the courtesy line after it
            paras.append(line)
        elif "\n" not in paras[-2]:
            paras[-2] = f"{paras[-2]} {line}"  # same paragraph, before the request
        else:
            paras.insert(len(paras) - 1, line)
    return "\n\n".join(paras)


def move_ask_last(body: str) -> str:
    """If the request ended up in the middle (e.g. before an 'Additionally...' paragraph),
    move that sentence to the end, so the email finishes with the next step."""
    paras = tx.paragraphs(body)
    if len(paras) < 2 or _ASK_RE.search(paras[-1]):
        return body
    for i in range(len(paras) - 2, -1, -1):
        if "\n" in paras[i]:
            continue
        sentences = tx.split_sentences(paras[i])
        asks = [s for s in sentences if "?" in s or _ASK_RE.search(s)]
        if not asks or len(asks) == len(sentences) and i == 0:
            continue
        ask = asks[-1]
        rest = " ".join(s for s in sentences if s is not ask)
        paras[i] = rest
        return "\n\n".join([p for p in paras if p] + [ask])
    return body


def subject_problems(subject: str) -> list[str]:
    problems: list[str] = []
    n = tx.count_words(subject)
    if not subject:
        return ["missing"]
    if len(subject) > SUBJECT_MAX_CHARS:
        problems.append(f"{len(subject)} characters, cut off on phones after ~{SUBJECT_MAX_CHARS}")
    if not SUBJECT_WORDS[0] <= n <= SUBJECT_WORDS[1]:
        problems.append(f"{n} words (want {SUBJECT_WORDS[0]}-{SUBJECT_WORDS[1]})")
    letters = [c for c in subject if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        problems.append("mostly capital letters")
    if spam := find_spam(subject):
        problems.append(f"spam trigger: {spam[0]!r}")
    if "[" in subject or "{" in subject:
        problems.append("contains a placeholder")
    return problems


def covered_points(email: Email, req: EmailRequest) -> tuple[list[str], list[str]]:
    text = f"{email.subject}\n{email.body}"
    covered = [p for p in req.points if tx.point_coverage(p, text) >= POINT_COVERED]
    return covered, [p for p in req.points if p not in covered]


def _check(name: str, passed: bool, detail: str, mandatory: bool = True) -> Check:
    worth = REQUIRED_POINTS if mandatory else RECOMMENDED_POINTS
    return Check(name=name, passed=passed, mandatory=mandatory, detail=detail,
                 points=worth if passed else 0, max_points=worth)


def run_checks(email: Email, req: EmailRequest) -> list[Check]:
    body = email.body
    lo, hi = LENGTH_RANGES[req.length]
    n = tx.count_words(body)
    paras = tx.paragraphs(body)
    checks: list[Check] = []

    problems = subject_problems(email.subject)
    checks.append(_check("Clear subject line", not problems,
                         "; ".join(problems) or f"{len(email.subject)} characters, "
                         f"{tx.count_words(email.subject)} words"))
    checks.append(_check("Length fits the chosen size", lo <= n <= hi,
                         f"{n} words in the body (target {lo}-{hi} for '{req.length}')"))

    if req.points:
        covered, missing = covered_points(email, req)
        checks.append(_check("Covers every key point", not missing,
                             f"{len(covered)}/{len(req.points)} covered"
                             + (f"; missing: {'; '.join(missing)}" if missing else "")))

    placeholders = tx.find_placeholders(email.full_text)
    checks.append(_check("No unfilled placeholders", not placeholders,
                         ", ".join(placeholders) or "none"))
    markdown = bool(_MARKDOWN_RE.search(body))
    checks.append(_check("No Markdown symbols", not markdown,
                         "email apps would show **, # or ` literally" if markdown
                         else "plain text only"))

    if req.recipient_name:
        named = tx.first_name(req.recipient_name).lower() in email.greeting.lower()
        checks.append(_check("Greets the recipient by name", named, email.greeting))
    if req.sender_name:
        signed = req.sender_name.lower() in email.sign_off.lower()
        checks.append(_check("Signed with the sender's name", signed,
                             email.sign_off.replace("\n", " / ")))

    ask = has_ask(body)
    checks.append(_check("Clear next step or request", ask,
                         "the ending asks for something specific" if ask
                         else "the reader does not know what to do next", mandatory=False))

    longest = max((tx.count_words(p) for p in paras), default=0)
    sentences = [s for p in paras for s in tx.split_sentences(p)]
    long_sentences = [s for s in sentences if tx.count_words(s) > MAX_SENTENCE_WORDS]
    readable = longest <= MAX_PARAGRAPH_WORDS and not long_sentences and len(paras) >= 2
    checks.append(_check("Easy to scan", readable,
                         f"{len(paras)} paragraphs, longest {longest} words, "
                         f"{len(long_sentences)} sentence(s) over {MAX_SENTENCE_WORDS} words",
                         mandatory=False))

    cliches = find_cliches(body)
    checks.append(_check("No filler phrases", not cliches,
                         ", ".join(repr(c) for c in cliches) or "none found", mandatory=False))
    spam = find_spam(email.full_text)
    checks.append(_check("No spam trigger words", not spam,
                         ", ".join(repr(s) for s in spam) or "none found", mandatory=False))

    if req.tone == "formal":
        informal = sorted({m.group(0).lower() for m in _INFORMAL_RE.finditer(body)})
        emoji = tx.has_emoji(body)
        checks.append(_check("Formal tone kept", not informal and not emoji,
                             ", ".join(informal + (["emoji"] if emoji else [])) or "consistent",
                             mandatory=False))

    claims = find_claims(body, " ".join([req.purpose, *req.points, req.reply_to]))
    checks.append(_check("No unsupported statistics", not claims,
                         f"{len(claims)} sentence(s) to verify" if claims else "none found",
                         mandatory=False))

    if req.reply_to:
        overlap = tx.point_coverage(req.reply_to[:1500], body)
        checks.append(_check("Responds to the original email", overlap >= 0.15,
                             f"{overlap:.0%} of the original's key words are addressed",
                             mandatory=False))
    return checks


def build_report(email: Email, req: EmailRequest, *, editor_draft: EditorReview | None = None,
                 editor_final: EditorReview | None = None, revised: bool = False,
                 revision_note: str = "") -> EmailReport:
    """Everything is computed from the final email that is passed in."""
    checks = run_checks(email, req)
    earned = sum(c.points for c in checks)
    possible = sum(c.max_points for c in checks)
    checks_score = 100 * earned / possible if possible else 0.0

    editor = editor_final if editor_final and editor_final.score is not None else None
    if editor is not None:
        raw = CHECKS_WEIGHT * checks_score + (1 - CHECKS_WEIGHT) * editor.score * 10
        parts = (f"{CHECKS_WEIGHT:.0%} measured checks ({earned}/{possible} points = "
                 f"{checks_score:.0f}) + {1 - CHECKS_WEIGHT:.0%} editor review "
                 f"({editor.score}/10)")
    else:
        raw = checks_score
        parts = (f"measured checks only ({earned}/{possible} points); the editor review "
                 f"was {'not run' if not req.review else 'unavailable'}")

    problems = [c.name for c in checks if not c.passed]
    if editor is None:
        problems.append("clarity and tone were not judged by an editor")
    score = round(raw)
    capped = bool(problems) and score > CAP_WITH_PROBLEMS
    if capped:
        score = CAP_WITH_PROBLEMS
    passed = all(c.passed for c in checks if c.mandatory)
    explanation = (f"{parts} = {raw:.0f}/100"
                   + (f", capped at {CAP_WITH_PROBLEMS} because: {'; '.join(problems)}"
                      if capped else "")
                   + (". Ready to send: every required check passed." if passed
                      else ". Not ready: at least one required check failed."))
    covered, missing = covered_points(email, req)
    lo, hi = LENGTH_RANGES[req.length]
    return EmailReport(
        score=score, passed=passed, explanation=explanation, checks=checks,
        words=tx.count_words(email.body), min_words=lo, max_words=hi,
        points_covered=covered, points_missing=missing, editor_draft=editor_draft,
        editor_final=editor_final, revised=revised, revision_note=revision_note,
    )


def check_points(email: Email, req: EmailRequest) -> tuple[int, int]:
    """(required checks passed, total points): used to compare two versions of an email."""
    checks = run_checks(email, req)
    return sum(c.passed for c in checks if c.mandatory), sum(c.points for c in checks)
