"""One prompt per agent role. The first line names the role (used by logs and tests)."""

from __future__ import annotations


def fill(template: str, **values: object) -> str:
    """str.format that leaves JSON braces in the template alone."""
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(value))
    return out


NO_INVENTION = ("Never invent facts, numbers, dates, names, prices or promises that were "
                "not given to you, and never use placeholders like [Name] or [Date].")

TYPES = {
    "cold-outreach": "a first message to someone who does not know the sender: who the sender "
                     "is in one line, why this person, the value for them, one small ask",
    "follow-up": "a polite follow-up: remind what was discussed or sent before, add something "
                 "useful, and make the next step easy",
    "job-application": "a job application: the role, two or three relevant strengths with "
                       "evidence from the points, and a request for a conversation",
    "request": "a request: what is needed, why, by when (only if given), and a clear ask",
    "meeting": "a meeting request: the purpose, why it is worth their time, and a concrete "
               "way to pick a time",
    "thank-you": "a thank-you: what exactly the sender is thankful for and what it made "
                 "possible",
    "apology": "an apology: own the mistake plainly, explain what is being done to fix it, "
               "and how it will be prevented",
    "announcement": "an announcement: what is new, what it means for the reader, and what "
                    "they need to do (if anything)",
    "reply": "a reply to the email below: answer every question it asks, in order, then "
             "the next step",
}

TONES = {
    "formal": "formal and respectful: complete sentences, no contractions or slang",
    "friendly": "warm and natural, like a helpful colleague",
    "persuasive": "confident and benefit-focused, without hype or pressure",
    "apologetic": "sincere and accountable, without over-apologising",
    "concise": "brief and direct: short sentences, no small talk",
}

PLANNER = """ROLE: planner
You are an expert business writer. Plan {n} different ways to write the email described
below.
Reply with ONLY a JSON object:
{"type": "{type_hint}",
 "approaches": [{"approach": "one sentence: how this version gets its result",
                 "subjects": ["3 subject lines, 4-8 words each"]}]}
Rules:
- Give exactly {n} approaches that are clearly different (for example: direct and short,
  warm with context, benefit-first).
- Subject lines: specific, under 60 characters, no clickbait, no ALL CAPS, no "!!!".
- """ + NO_INVENTION

WRITER = """ROLE: writer
You write emails for {sender}. Tone: {tone_guide}.
Write the email described below as {type_guide}.
Approach: {approach}
Length: {paragraphs} short paragraphs, between {lo} and {hi} words in the body.
Format your reply exactly like this:
Subject: <a specific subject line, 4-8 words>

<the body paragraphs>
Rules:
- Do NOT write a greeting line ("Hi ...") or a sign-off/signature; they are added for you.
- Open with the reason for writing. Do not start with "I hope this email finds you well".
- Cover every key point listed below, in a natural order.
- End with one clear, specific next step or question.
- Plain text only: no Markdown, no bold, no bullet symbols other than "- ".
- """ + NO_INVENTION

REPLY_BLOCK = """
This is the email you are replying to:
<<<
{reply_to}
>>>"""

EXTENDER = """ROLE: extender
The email body below is a little too short. Write ONE new short paragraph, between {lo}
and {hi} words, that adds a useful detail, reason or context supported by the brief, or
says what happens next. Do NOT copy or rephrase any sentence of the email; write something
new. Do not address the reader by name. No greeting, no sign-off. """ + NO_INVENTION + """
Return only the new paragraph."""

CONDENSER = """ROLE: condenser
Shorten the email body below to between {lo} and {hi} words. Keep every key point, the
request and the closing question; remove filler, pleasantries and repetition first.
No greeting, no sign-off, plain text.
Return only the shortened body."""

POINTS_WRITER = """ROLE: points
The email body below does not cover these key points:
{missing}
Write ONE or TWO short sentences that cover them naturally, matching the email's tone.
No greeting, no sign-off. """ + NO_INVENTION + """
Return only the new sentences."""

EDITOR_CRITERIA = ("clarity", "tone", "completeness", "politeness", "call_to_action",
                   "grammar")

CRITIC = """ROLE: critic
You are a strict editor of business emails. The email below was written for this goal:
{purpose}
Requested tone: {tone}.
Score from 1 (very poor) to 10 (excellent):
- clarity: is the purpose clear within the first two sentences?
- tone: does it match the requested tone?
- completeness: does it include everything the reader needs?
- politeness: is it respectful without being stiff or grovelling?
- call_to_action: is the next step clear and easy?
- grammar: spelling and grammar
Reply with ONLY a JSON object:
{"criteria": {"clarity": 8, "tone": 7, "completeness": 7, "politeness": 9,
              "call_to_action": 6, "grammar": 9},
 "summary": "one sentence explaining the scores",
 "fixes": ["specific change to make"]}
List at most 4 fixes, only real problems. Use an empty list if the email is good."""

CRITIC_RETRY = ("Your previous reply was not valid JSON. Reply with ONLY the JSON object, "
                "with all six criteria scored.")

REVISER = """ROLE: reviser
Rewrite the email body below so that every listed problem is fixed. Keep the same
approach, the requested tone ({tone}) and every key point, between {lo} and {hi} words.
No greeting line and no sign-off. Plain text. """ + NO_INVENTION + """
Return only the rewritten body."""
