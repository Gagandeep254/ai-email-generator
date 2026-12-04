"""Turning model output into a clean email, and the small text helpers the checks use.

The greeting and sign-off are built in code from the recipient, sender and tone, so they
are always correct; the model only writes the subject and the body. Whatever greeting or
signature the model adds anyway is removed here.
"""

from __future__ import annotations

import re
from collections.abc import Callable

STOPWORDS = frozenset("""
a an the and or but if then so of to in on at by for with from as into about over under
is are was were be been being am do does did done have has had having can could will would
shall should may might must it its it's this that these those there here their them they
you your yours we our us i me my he she his her him not no nor than too very just also more
most such which who whom whose what when where why how all any both each few other some own
same only can't don't won't isn't aren't let lets get gets got make makes use using used
please thanks thank hi hello dear
""".split())

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
_SENTENCE_RE = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]*[A-Z0-9])")
_LABEL_RE = re.compile(
    r"^\s*(?:(?:sure|certainly|of course|absolutely|okay|ok)[!,.]?\s*)?"
    r"(?:here(?:'s| is) (?:your|the|a)[^\n:]*:|email:|body:|draft:|"
    r"(?:option|variation|version) \d+:)\s*$", re.IGNORECASE)
_SUBJECT_RE = re.compile(r"^\s*\**\s*subject(?: line)?\s*\**\s*:\s*\**\s*(.+?)\s*\**\s*$",
                         re.IGNORECASE)
_GREETING_RE = re.compile(
    r"^\s*(?:hi|hello|hey|dear|greetings|good (?:morning|afternoon|evening)|"
    r"to whom it may concern)\b(?:\s+[\w.'’-]+){0,4}\s*[,!:.]?\s*$", re.IGNORECASE)
_INLINE_GREETING_RE = re.compile(
    r"^\s*(?:hi|hello|hey|dear)(?:\s+[A-Z][\w.'’-]*){0,2}\s*,\s+", re.IGNORECASE)
_SIGN_OFF_RE = re.compile(
    r"^\s*(?:best(?: regards| wishes)?|kind regards|warm(?:est)? regards|regards|sincerely|"
    r"yours (?:sincerely|faithfully|truly)|thanks(?: again| so much)?|thank you|cheers|"
    r"many thanks|all the best|with gratitude|respectfully|talk soon)\s*[,.!]?\s*$",
    re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(
    r"\[[^\]\n]{2,40}\]|\{\{?[^}\n]{2,40}\}?\}|<[A-Za-z][^>\n]{1,30}>|\bX{3,}\b|\bTBD\b|"
    r"\b(?:your|recipient's|company) name here\b", re.IGNORECASE)
_EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF]")


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)


def count_words(text: str) -> int:
    return len(words(text))


def content_tokens(text: str) -> list[str]:
    out = []
    for w in words(text):
        w = w.lower().replace("’", "'").strip("'-")
        if w and w not in STOPWORDS and len(w) > 1:
            out.append(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def split_sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.split(paragraph.strip()) if s.strip()]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def find_placeholders(text: str) -> list[str]:
    return sorted({m.group(0) for m in _PLACEHOLDER_RE.finditer(text)})


_COMPANY_WORDS = ("company", "organization", "organisation", "firm", "team", "business")
_ROLE_WORDS = ("position", "role", "job title", "job")


def fill_placeholders(body: str, *, sender_name: str = "", recipient_name: str = "",
                      keep: Callable[[str], bool] = lambda s: False) -> str:
    """Replace placeholders the model left despite the instructions with something true
    ("[Company Name]" -> "your company"), and drop sentences whose placeholder cannot be
    filled (a "[Date]" nobody gave us) unless `keep` says the sentence is needed."""
    def replace(match: re.Match[str]) -> str:
        inner = match.group(0).strip("[]{}<> ").lower()
        if any(w in inner for w in ("your name", "my name", "sender")) and sender_name:
            return sender_name
        if any(w in inner for w in _COMPANY_WORDS):
            return "your company"
        if any(w in inner for w in _ROLE_WORDS):
            return "this role"
        if ("recipient" in inner or inner in {"name", "first name"}) and recipient_name:
            return first_name(recipient_name)
        return match.group(0)

    if not _PLACEHOLDER_RE.search(body):
        return body
    out = []
    for paragraph in paragraphs(_PLACEHOLDER_RE.sub(replace, body)):
        if "\n" in paragraph:
            lines = [ln for ln in paragraph.splitlines()
                     if not _PLACEHOLDER_RE.search(ln) or keep(ln)]
            paragraph = "\n".join(lines)
        else:
            paragraph = " ".join(s for s in split_sentences(paragraph)
                                 if not _PLACEHOLDER_RE.search(s) or keep(s))
        if paragraph.strip():
            out.append(paragraph)
    body = "\n\n".join(out)
    # "at your company" reads fine, "of your company's team" too; fix "the your company"
    return re.sub(r"\b(?:the|a|an)\s+your company\b", "your company", body,
                  flags=re.IGNORECASE)


def novel_sentences(addition: str, body: str, *, limit: float = 0.6) -> str:
    """Only the sentences of `addition` that say something the body does not already say."""
    said = set(content_tokens(body))
    said_keys = {" ".join(w.lower() for w in words(s))
                 for p in paragraphs(body) for s in split_sentences(p)}
    kept = []
    for paragraph in paragraphs(addition):
        for sentence in split_sentences(paragraph):
            tokens = set(content_tokens(sentence))
            key = " ".join(w.lower() for w in words(sentence))
            if not tokens or key in said_keys or _PLACEHOLDER_RE.search(sentence):
                continue
            if len(tokens & said) / len(tokens) > limit:
                continue
            said |= tokens
            kept.append(sentence)
    return " ".join(kept)


def has_emoji(text: str) -> bool:
    return bool(_EMOJI_RE.search(text))


def strip_markdown(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    text = re.sub(r"^```[^\n]*\n?|^```\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[*•]\s+", "- ", text, flags=re.MULTILINE)
    return text.replace("**", "")


def clean_subject(subject: str) -> str:
    subject = strip_markdown(subject).strip()
    for _ in range(3):  # '1. "Subject: Budget review."' needs several passes
        before = subject
        subject = re.sub(r"^\s*(?:subject(?: line)?\s*:\s*|\d+[.)]\s*|[-*•]\s*)", "",
                         subject, flags=re.IGNORECASE)
        subject = subject.strip().strip('"“”\'').strip().rstrip(".").strip()
        if subject == before:
            break
    return subject[:1].upper() + subject[1:]


def parse_email(raw: str) -> tuple[str, str]:
    """Model reply -> (subject, body). The greeting and the signature are removed; the
    agent adds its own."""
    text = raw.replace("\r\n", "\n").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    lines = [ln for ln in text.splitlines() if not _LABEL_RE.match(ln)]

    subject = ""
    head, rest = lines[:8], lines[8:]
    for line in [ln for ln in head if _SUBJECT_RE.match(ln)]:
        # a revision sometimes repeats "Subject: ..." under the one we gave it
        subject = subject or clean_subject(_SUBJECT_RE.match(line).group(1))
        head.remove(line)
    lines = head + rest
    text = strip_markdown("\n".join(lines)).strip().strip('"“”').strip()

    body_lines = text.splitlines()
    while body_lines and not body_lines[0].strip():
        body_lines.pop(0)
    if body_lines and _GREETING_RE.match(body_lines[0]):
        body_lines.pop(0)
    elif body_lines:  # "Hi Sarah, I wanted to..." on one line
        body_lines[0] = _INLINE_GREETING_RE.sub("", body_lines[0], count=1)
        body_lines[0] = body_lines[0][:1].upper() + body_lines[0][1:]
    # cut the signature: the last sign-off line and everything after it
    for i in range(len(body_lines) - 1, max(-1, len(body_lines) - 8), -1):
        if _SIGN_OFF_RE.match(body_lines[i]):
            body_lines = body_lines[:i]
            break
    body = "\n".join(body_lines).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return subject, drop_repeated_sentences(body)


_FILLER_OPENERS = re.compile(
    r"^(?:i hope (?:this|my)(?: e-?mail| message| note)? finds you well|"
    r"i hope you(?:'re| are) (?:doing )?well|i trust you are well|"
    r"i hope you(?:'re| are) having a (?:great|good) (?:day|week))[^.!?]*[.!?]$",
    re.IGNORECASE)
NEAR_DUPLICATE = 0.8  # share of a sentence's key words already said earlier
MAX_PARAGRAPH_WORDS = 60


def drop_repeated_sentences(body: str) -> str:
    """Remove filler openers, exact repeats, and sentences that only restate what was
    already said. The last paragraph (the request) is never touched."""
    seen: set[str] = set()
    said: set[str] = set()
    out: list[str] = []
    paras = paragraphs(body)
    for index, paragraph in enumerate(paras):
        if "\n" in paragraph or index == len(paras) - 1 and index > 0:
            out.append(paragraph)
            said.update(content_tokens(paragraph))
            continue
        kept = []
        for sentence in split_sentences(paragraph):
            key = " ".join(w.lower() for w in words(sentence))
            tokens = set(content_tokens(sentence))
            if _FILLER_OPENERS.match(sentence.replace("’", "'")):
                continue
            if len(key) > 20 and key in seen:
                continue
            if len(tokens) >= 8 and len(tokens & said) / len(tokens) >= NEAR_DUPLICATE:
                continue
            seen.add(key)
            said.update(tokens)
            kept.append(sentence)
        if kept:
            out.extend(split_long(" ".join(kept)))
    return "\n\n".join(out)


def split_long(paragraph: str, max_words: int = MAX_PARAGRAPH_WORDS) -> list[str]:
    """Break a wall of text into paragraphs of a few sentences each."""
    sentences = split_sentences(paragraph)
    if count_words(paragraph) <= max_words or len(sentences) < 3:
        return [paragraph]
    chunks: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        if current and count_words(" ".join(current + [sentence])) > max_words * 0.75:
            chunks.append(" ".join(current))
            current = []
        current.append(sentence)
    if current:
        chunks.append(" ".join(current))
    return chunks


def drop_incomplete_tail(body: str) -> str:
    """Remove a final sentence that was cut off by the output limit."""
    paras = paragraphs(body)
    if not paras:
        return body
    last = paras[-1]
    if "\n" in last or re.search(r"[.!?:)\]\"'”]\s*$", last):
        return body
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", last)]
    if ends:
        paras[-1] = last[:ends[-1]].strip()
    else:
        paras.pop()
    return "\n\n".join(paras)


def strip_vocative(text: str, name: str) -> str:
    """'Priya, the report will...' -> 'The report will...'"""
    first = first_name(name)
    if not first:
        return text
    text = re.sub(rf"^\s*{re.escape(first)}\s*,\s*", "", text, flags=re.IGNORECASE)
    return text[:1].upper() + text[1:]


def first_name(name: str) -> str:
    parts = [p for p in name.replace(",", " ").split()
             if p.rstrip(".").lower() not in {"mr", "mrs", "ms", "dr", "prof"}]
    return parts[0] if parts else ""


def greeting(recipient_name: str, recipient_role: str, tone: str) -> str:
    name = recipient_name.strip()
    if tone == "formal":
        if name:
            return f"Dear {name},"
        role = recipient_role.strip()
        return f"Dear {role.title()}," if role and len(role) <= 40 else "Hello,"
    return f"Hi {first_name(name)}," if name else "Hi there,"


def sign_off(sender_name: str, sender_role: str, tone: str) -> str:
    closing = {"formal": "Kind regards,", "friendly": "Best,", "persuasive": "Best regards,",
               "apologetic": "Sincerely,", "concise": "Thanks,"}[tone]
    lines = [closing]
    if sender_name.strip():
        lines.append(sender_name.strip())
        if sender_role.strip():
            lines.append(sender_role.strip())
    return "\n".join(lines)


def similarity(a: str, b: str) -> float:
    """Share of the shorter text's content-word pairs that also occur in the other."""
    def pairs(text: str) -> set[tuple[str, str]]:
        tokens = content_tokens(text)
        return set(zip(tokens, tokens[1:], strict=False))

    pa, pb = pairs(a), pairs(b)
    if not pa or not pb:
        return 0.0
    return len(pa & pb) / min(len(pa), len(pb))


def point_coverage(point: str, body: str) -> float:
    """How much of a key point's content shows up in the email (0-1)."""
    wanted = set(content_tokens(point))
    if not wanted:
        return 1.0
    have = set(content_tokens(body))
    return len(wanted & have) / len(wanted)
