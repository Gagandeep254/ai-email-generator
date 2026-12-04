"""The email agent.

Pipeline for each variation:
  1. plan     - the email type, distinct approaches and subject line options
  2. write    - subject and body to a word budget, in the chosen tone
  3. polish   - clean the text, add any missing key point, fit the length, pick the best
                subject, add a correct greeting and sign-off
  4. review   - an editor scores six criteria and lists fixes
  5. revise   - flagged problems are fixed; the rewrite is kept only if it is not worse
  6. report   - checks and score computed from the final email
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from email_agent import checks, prompts
from email_agent import text as tx
from email_agent.llm import LLM, LLMError, system, user
from email_agent.llm.jsonutil import extract_json
from email_agent.models import (
    LENGTH_RANGES,
    EditorReview,
    Email,
    EmailRequest,
    EmailSet,
)

log = logging.getLogger(__name__)

PARAGRAPHS = {"short": "2", "medium": "3", "long": "4 to 5"}
TOKENS_PER_WORD = 1.6  # generous, so the cap only stops runaway replies
RESIZE_ATTEMPTS = 2
SIMILAR = 0.6
_CRITERION_RE = re.compile(
    r"[\"']?(" + "|".join(prompts.EDITOR_CRITERIA) + r")[\"']?\s*[:=]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE)
_FALLBACK_APPROACHES = (
    "Direct and short: the request in the first sentence, then only what supports it",
    "Warm with context: a line of context first, then the request and why it matters",
    "Benefit-first: lead with what the reader gains, then the request",
)


@dataclass
class Approach:
    approach: str
    subjects: list[str] = field(default_factory=list)


def _noop(_: str) -> None:
    return None


def _distance(n: int, lo: int, hi: int) -> int:
    return 0 if lo <= n <= hi else (lo - n if n < lo else n - hi)


class EmailAgent:
    def __init__(self, llm: LLM, progress: Callable[[str], None] | None = None) -> None:
        self.llm = llm
        self.progress = progress or _noop

    def _ask(self, step: str, system_prompt: str, user_prompt: str, *,
             temperature: float = 0.7, max_tokens: int = 800, json_mode: bool = False) -> str:
        started = time.perf_counter()
        kwargs = {"json_mode": True} if json_mode else {}
        reply = self.llm.chat([system(system_prompt), user(user_prompt)],
                              temperature=temperature, max_tokens=max_tokens, **kwargs)
        log.info("%s: %.1fs, %d words", step, time.perf_counter() - started,
                 tx.count_words(reply))
        return reply

    @staticmethod
    def brief(req: EmailRequest) -> str:
        lines = [f"Goal: {req.purpose}"]
        if req.points:
            lines.append("Key points to cover:\n" + "\n".join(f"- {p}" for p in req.points))
        if req.recipient_name or req.recipient_role:
            lines.append("Recipient: " + ", ".join(
                x for x in (req.recipient_name, req.recipient_role) if x))
        if req.sender_name or req.sender_role:
            lines.append("Sender: " + ", ".join(
                x for x in (req.sender_name, req.sender_role) if x))
        text = "\n".join(lines)
        if req.reply_to:
            text += prompts.fill(prompts.REPLY_BLOCK, reply_to=req.reply_to[:4000])
        return text

    def token_cap(self, req: EmailRequest) -> int:
        return int(LENGTH_RANGES[req.length][1] * TOKENS_PER_WORD) + 80

    # -- 1. plan -------------------------------------------------------------------

    def plan(self, req: EmailRequest) -> tuple[str, list[Approach]]:
        self.progress("Planning approaches and subject lines")
        auto = req.email_type == "auto"
        type_hint = "|".join(prompts.TYPES) if auto else req.email_type
        email_type = "reply" if auto and req.reply_to else req.email_type
        approaches: list[Approach] = []
        system_prompt = prompts.fill(prompts.PLANNER, n=req.variations, type_hint=type_hint)
        for attempt in range(2):
            try:
                data = extract_json(self._ask("plan", system_prompt, self.brief(req),
                                              temperature=0.8, json_mode=True))
            except LLMError as exc:
                log.warning("plan attempt %d failed: %s", attempt + 1, exc)
                continue
            if not isinstance(data, dict):
                continue
            if email_type == "auto" and str(data.get("type")) in prompts.TYPES:
                email_type = str(data["type"])
            approaches = self._parse_approaches(data)
            if len(approaches) >= req.variations:
                break
        if email_type == "auto":
            email_type = "request"
        for fallback in _FALLBACK_APPROACHES:
            if len(approaches) >= req.variations:
                break
            if all(fallback != a.approach for a in approaches):
                approaches.append(Approach(fallback))
        return email_type, approaches[:req.variations]

    @staticmethod
    def _parse_approaches(data: dict) -> list[Approach]:
        out: list[Approach] = []
        seen: set[str] = set()
        for item in data.get("approaches") or []:
            if not isinstance(item, dict):
                continue
            text = str(item.get("approach") or "").strip()
            if not text or text.lower() in seen:
                continue
            seen.add(text.lower())
            subjects = [tx.clean_subject(str(s)) for s in item.get("subjects") or []]
            out.append(Approach(text, [s for s in subjects if s]))
        return out

    # -- 2. write ------------------------------------------------------------------

    def write(self, approach: Approach, email_type: str, req: EmailRequest) -> str:
        lo, hi = LENGTH_RANGES[req.length]
        sender = req.sender_name or "the sender"
        if req.sender_role:
            sender += f" ({req.sender_role})"
        system_prompt = prompts.fill(
            prompts.WRITER, sender=sender, tone_guide=prompts.TONES[req.tone],
            type_guide=prompts.TYPES[email_type], approach=approach.approach,
            paragraphs=PARAGRAPHS[req.length], lo=lo + (hi - lo) // 6, hi=hi - (hi - lo) // 6)
        return self._ask("write", system_prompt, self.brief(req), temperature=0.7,
                         max_tokens=self.token_cap(req))

    # -- 3. polish -----------------------------------------------------------------

    @staticmethod
    def fix_placeholders(body: str, req: EmailRequest) -> str:
        def needed(sentence: str) -> bool:
            return any(tx.point_coverage(p, sentence) >= 0.5 for p in req.points)

        return tx.fill_placeholders(body, sender_name=req.sender_name,
                                    recipient_name=req.recipient_name, keep=needed)

    def add_missing_points(self, body: str, req: EmailRequest) -> str:
        probe = Email(approach="", subject="", greeting="", body=body, sign_off="")
        _, missing = checks.covered_points(probe, req)
        if not missing:
            return body
        self.progress(f"Adding {len(missing)} missing key point(s)")
        try:
            reply = self._ask("points", prompts.fill(
                prompts.POINTS_WRITER, missing="\n".join(f"- {p}" for p in missing)),
                body, temperature=0.5, max_tokens=200)
        except LLMError as exc:
            log.warning("adding points failed: %s", exc)
            return body
        _, addition = tx.parse_email(reply)
        addition = tx.drop_incomplete_tail(addition)
        if not addition:
            return body
        paras = tx.paragraphs(body)
        at = len(paras) - 1 if len(paras) > 1 else len(paras)  # keep the ask last
        return "\n\n".join(paras[:at] + tx.paragraphs(addition) + paras[at:])

    def extend(self, body: str, req: EmailRequest, missing: int) -> str:
        """Ask for one new paragraph. Small models often echo the body back, so only the
        sentences that are actually new are kept, and a second, warmer try is made."""
        lo = max(20, missing + 5)
        for attempt in range(2):
            try:
                reply = self._ask("extend", prompts.fill(prompts.EXTENDER, lo=lo, hi=lo + 30),
                                  self.brief(req) + "\n\nEmail body:\n" + body,
                                  temperature=0.6 + 0.3 * attempt, max_tokens=200)
            except LLMError as exc:
                log.warning("extend failed: %s", exc)
                return body
            _, addition = tx.parse_email(reply)
            addition = tx.strip_vocative(tx.drop_incomplete_tail(addition), req.recipient_name)
            addition = tx.novel_sentences(addition, body)
            if tx.count_words(addition) >= 8:
                paras = tx.paragraphs(body)
                at = len(paras) - 1 if len(paras) > 1 else len(paras)
                return "\n\n".join(paras[:at] + [addition] + paras[at:])
            log.info("extend attempt %d added nothing new", attempt + 1)
        return body

    def fit_length(self, body: str, req: EmailRequest) -> str:
        lo, hi = LENGTH_RANGES[req.length]
        best = body
        for _ in range(RESIZE_ATTEMPTS):
            n = tx.count_words(best)
            if lo <= n <= hi:
                return best
            self.progress(f"Adjusting length: {n} words, target {lo}-{hi}")
            if n < lo:
                best = self.extend(best, req, lo - n)
                continue
            try:
                reply = self._ask("condense", prompts.fill(
                    prompts.CONDENSER, lo=lo + (hi - lo) // 6, hi=hi - (hi - lo) // 6),
                    best, temperature=0.4, max_tokens=self.token_cap(req))
            except LLMError as exc:
                log.warning("condense failed: %s", exc)
                break
            _, candidate = tx.parse_email(reply)
            if not candidate or _distance(tx.count_words(candidate), lo, hi) >= \
                    _distance(n, lo, hi):
                break
            best = candidate
        return self.trim(best, req)

    @staticmethod
    def trim(body: str, req: EmailRequest) -> str:
        """Last resort when the model will not shorten: drop sentences from the middle that
        do not carry a key point, keeping the opening and the closing ask."""
        lo, hi = LENGTH_RANGES[req.length]
        paras = tx.paragraphs(body)
        if tx.count_words(body) <= hi or len(paras) < 2:
            return body

        def needed(sentence: str) -> bool:
            return any(tx.point_coverage(p, sentence) >= 0.5 for p in req.points)

        for i in range(len(paras) - 2, 0, -1):  # middle paragraphs, from the end
            sentences = tx.split_sentences(paras[i])
            for sentence in reversed(sentences[:]):
                total = tx.count_words("\n\n".join(paras))
                if total <= hi:
                    return "\n\n".join(p for p in paras if p)
                if needed(sentence) or total - tx.count_words(sentence) < lo:
                    continue
                sentences.remove(sentence)
                paras[i] = " ".join(sentences)
        return "\n\n".join(p for p in paras if p)

    @staticmethod
    def best_subject(options: list[str], purpose: str = "") -> str:
        """Fewest problems first, then the option most about the goal (so a subject built
        around a side detail loses), then a length that reads well on a phone."""
        options = [o for o in dict.fromkeys(options) if o]
        if not options:
            return ""

        def relevance(subject: str) -> float:
            return round(tx.point_coverage(subject, purpose), 1) if purpose else 0.0

        return min(options, key=lambda s: (len(checks.subject_problems(s)), -relevance(s),
                                           abs(len(s) - 40)))

    @staticmethod
    def fallback_subject(req: EmailRequest, email_type: str = "") -> str:
        """A safe subject when every model option fails the checks: the goal without its
        instruction words; for a reply, the answer to their question comes first."""
        def tidy(text: str) -> str:
            words = tx.words(text)[:8]
            while words and words[-1].lower() in tx.STOPWORDS:  # never end on "the new"
                words.pop()
            text = " ".join(words)
            return text[:1].upper() + text[1:]

        goal = re.sub(r"^(?:i (?:want|need|would like) to\s+|please\s+)", "", req.purpose,
                      flags=re.IGNORECASE)
        goal = re.sub(r"^(?:reply|respond|write|send|email)\s+(?:to\s+)?(?:the|my|our)?\s*"
                      r"\w+\s+and\s+", "", goal, flags=re.IGNORECASE)
        goal = re.sub(r"^apply(?:ing)? for\b", "Application for", goal, flags=re.IGNORECASE)
        candidates = [tidy(goal)]
        if email_type == "reply":  # a reply is about what they asked: lead with the answer
            candidates = [f"Re: {tidy(p)}" for p in req.points] + candidates
        for subject in candidates:
            if subject and not checks.subject_problems(subject):
                return subject
        return {"reply": "Re: your message", "job-application": "Job application",
                "thank-you": "Thank you", "apology": "My apologies"}.get(email_type,
                                                                        "Quick question")

    def polish(self, raw: str, approach: Approach, req: EmailRequest,
               email_type: str = "request") -> Email:
        lo, _ = LENGTH_RANGES[req.length]
        subject, body = tx.parse_email(raw)
        body = tx.drop_incomplete_tail(body)
        body = self.fix_placeholders(body, req)
        body = self.add_missing_points(body, req)
        body = self.fit_length(body, req)
        body = checks.replace_cliches(body)
        body = checks.move_ask_last(tx.drop_repeated_sentences(body))
        body = checks.ensure_ask(body, email_type)
        if tx.count_words(body) < lo:
            body = checks.pad_to_minimum(body, lo)
        options = [s for s in (subject, *approach.subjects) if not tx.find_placeholders(s)]
        chosen = self.best_subject(options, req.purpose)
        if not chosen or checks.subject_problems(chosen):
            fallback = self.fallback_subject(req, email_type)
            if not chosen or len(checks.subject_problems(fallback)) < \
                    len(checks.subject_problems(chosen)):
                chosen = fallback
        return Email(
            approach=approach.approach, subject=chosen,
            subject_alternatives=[s for s in dict.fromkeys(options) if s and s != chosen][:3],
            greeting=tx.greeting(req.recipient_name, req.recipient_role, req.tone),
            body=body, sign_off=tx.sign_off(req.sender_name, req.sender_role, req.tone))

    # -- 4. review -----------------------------------------------------------------

    def review(self, email: Email, req: EmailRequest, stage: str) -> tuple[EditorReview,
                                                                           list[str]]:
        system_prompt = prompts.fill(prompts.CRITIC, purpose=req.purpose,
                                     tone=prompts.TONES[req.tone])
        data: dict | None = None
        error = ""
        for attempt in range(2):
            ask = email.full_text if attempt == 0 else email.full_text + "\n\n" + \
                prompts.CRITIC_RETRY
            try:
                reply = self._ask(f"review {stage}", system_prompt, ask, temperature=0.2,
                                  max_tokens=500, json_mode=True)
            except LLMError as exc:
                error = str(exc)
                continue
            try:
                parsed = extract_json(reply)
            except LLMError as exc:
                parsed = self._scrape(reply)
                error = str(exc)
            if isinstance(parsed, dict) and self._criteria(parsed):
                data = parsed
                break
            error = error or "reply had no scores"
        if data is None:
            log.warning("%s review failed: %s", stage, error)
            return EditorReview(note=f"editor review failed twice: {error}"), []
        criteria = self._criteria(data)
        review = EditorReview(score=round(sum(criteria.values()) / len(criteria)),
                              criteria=criteria,
                              summary=str(data.get("summary") or "").strip()[:300])
        fixes = [str(f).strip() for f in data.get("fixes") or [] if str(f).strip()]
        return review, fixes[:4]

    @staticmethod
    def _criteria(data: dict) -> dict[str, int]:
        raw = data.get("criteria") if isinstance(data.get("criteria"), dict) else data
        out: dict[str, int] = {}
        for key in prompts.EDITOR_CRITERIA:
            try:
                out[key] = min(10, max(1, round(float(raw[key]))))
            except (KeyError, TypeError, ValueError):
                continue
        return out if len(out) >= len(prompts.EDITOR_CRITERIA) - 1 else {}

    @staticmethod
    def _scrape(reply: str) -> dict | None:
        found = {k.lower(): float(v) for k, v in _CRITERION_RE.findall(reply)}
        return {"criteria": found, "fixes": []} if found else None

    # -- 5. revise -----------------------------------------------------------------

    def revise(self, email: Email, fixes: list[str], approach: Approach,
               req: EmailRequest, email_type: str = "request") -> tuple[Email, bool, str]:
        failed = [f"{c.name}: {c.detail}" for c in checks.run_checks(email, req)
                  if not c.passed]
        problems = fixes + failed
        if not problems:
            return email, False, "nothing to fix"
        self.progress("Revising the flagged problems")
        lo, hi = LENGTH_RANGES[req.length]
        try:
            reply = self._ask("revise", prompts.fill(prompts.REVISER, tone=req.tone, lo=lo,
                                                     hi=hi),
                              self.brief(req) + "\n\nProblems to fix:\n- "
                              + "\n- ".join(problems) + "\n\nEmail body:\n" + email.body,
                              temperature=0.5, max_tokens=self.token_cap(req))
        except LLMError as exc:
            return email, False, f"revision failed, original kept ({exc})"
        candidate = self.polish(f"Subject: {email.subject}\n\n{reply}",
                                Approach(approach.approach, approach.subjects), req, email_type)
        if not candidate.body:
            return email, False, "revision was empty, original kept"
        if checks.check_points(candidate, req) < checks.check_points(email, req):
            return email, False, "revision scored lower on the checks, original kept"
        return candidate, True, f"fixed: {'; '.join(problems)[:300]}"

    # -- run -----------------------------------------------------------------------

    def create(self, approach: Approach, email_type: str, req: EmailRequest) -> Email:
        email = self.polish(self.write(approach, email_type, req), approach, req, email_type)
        draft = final = None
        revised, note = False, "review turned off"
        if req.review:
            self.progress("Editor review")
            draft, fixes = self.review(email, req, "draft")
            low = [f"Improve the {k.replace('_', ' ')} (scored {v}/10)"
                   for k, v in draft.criteria.items() if v <= 6]
            email, revised, note = self.revise(email, fixes + low, approach, req, email_type)
            final = self.review(email, req, "final")[0] if revised else draft
        email.report = checks.build_report(email, req, editor_draft=draft,
                                           editor_final=final, revised=revised,
                                           revision_note=note)
        return email

    def run(self, req: EmailRequest) -> EmailSet:
        email_type, approaches = self.plan(req)
        emails: list[Email] = []
        for i, approach in enumerate(approaches, start=1):
            self.progress(f"Writing variation {i}/{len(approaches)}")
            emails.append(self.create(approach, email_type, req))
        highest = 0.0
        for i in range(len(emails)):
            for j in range(i + 1, len(emails)):
                highest = max(highest, tx.similarity(emails[i].body, emails[j].body))
        provider = getattr(self.llm, "last_provider", None) or getattr(self.llm, "name", "")
        self.progress("Done")
        return EmailSet(request=req, emails=emails, email_type=email_type,
                        provider=provider or "",
                        distinct=highest <= SIMILAR, similarity=round(highest, 2))
