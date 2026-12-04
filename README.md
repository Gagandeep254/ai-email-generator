# AI Email Generator

[![CI](https://github.com/Gagandeep254/ai-email-generator/actions/workflows/ci.yml/badge.svg)](https://github.com/Gagandeep254/ai-email-generator/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B)
![License](https://img.shields.io/badge/license-MIT-green)

An AI agent that turns a goal and a few bullet points into a clear email that's actually
ready to send: every point covered, a subject line that works, the right greeting and
sign-off, and no `[Your Name]` left behind.

This is the third project in my AI tools series. Most AI email tools get you 80% of the way
and then leave the embarrassing 20% for you to catch: a placeholder in the signature, the
one point you really needed to make quietly dropped, or an opener like "I hope this email
finds you well" that everyone skips. This agent writes the email and then checks it for
exactly those problems before you see it.

It runs completely on your own machine with [Ollama](https://ollama.com), so no API key is
needed. A free Groq or Gemini key works too.

## What it does

- **Covers every key point.** You list what the email must say; each point is checked
  against the finished email, and anything missing is written back in before the closing
  request.
- **Different approaches.** One to three variations: for example direct and short, warm
  with context, or benefit-first, each with its own subject line options.
- **Ten email types.** Cold outreach, follow-up, job application, request, meeting, thank
  you, apology, announcement and replies. Paste an email you received and it answers it.
  Leave it on "auto" and it picks the type from your goal.
- **Greetings and signatures done in code.** The model only writes the subject and the
  body. The greeting ("Hi Sarah," or "Dear Hiring Manager,") and the sign-off ("Kind
  regards," + your name and role) are built from your inputs and the tone, so they're
  always right.
- **The right length.** Short (50–120 words), medium (120–220) or long (220–350). Long
  emails are condensed, and if the model won't shorten them, sentences are trimmed from the
  middle without touching your key points or the closing request.
- **A subject line that works.** Under 60 characters, 3–10 words, no ALL CAPS, no spam
  triggers. The best of several options is picked and the others are shown too.
- **Editor review.** An AI editor scores clarity, tone, completeness, politeness, the next
  step and grammar. Flagged problems are fixed, and a rewrite is only kept if it isn't
  worse.
- **An honest score.** 70% measured checks and 30% editor, every check shown as Passed,
  Failed or Warning, and never 100 while anything is still wrong.

## How it works

```mermaid
flowchart TD
    I[Goal, key points, names, tone, length] --> P[1. Plan<br/>email type, approaches, subject options]
    P --> W[2. Write<br/>subject and body to a word budget]
    W --> C[3. Polish<br/>clean, add missing points, fit length,<br/>best subject, greeting and sign-off]
    C --> E{4. Editor review<br/>6 criteria + fixes}
    E -- problems --> R[5. Revise<br/>kept only if not worse]
    R --> F
    E -- looks good --> F[6. Report<br/>checks and score from the final email]
```

Problems I had to solve along the way:

| Problem | Fix |
|---|---|
| Models leave `[Your Name]`, `[Date]` and similar placeholders | The model never writes the greeting or signature, and any remaining placeholder fails a required check |
| A key point silently disappears | Every point is matched against the email; missing ones are added back by a focused follow-up |
| Replies start with "Sure! Here is your email:" | Labels, Markdown, model-written greetings and signatures are stripped before anything is checked |
| "Thanks for your help!" was mistaken for a sign-off | The signature is only cut at a line that is nothing but a closing phrase |
| Small models ignore word counts | Paragraph targets, an output cap, and a safe trim that keeps key points and the request |
| Asked for "one more paragraph", the model repeats the email | Only sentences that say something new are kept, with a second try |
| `[Company Name]` slips in anyway | Filled with something true ("your company", your name) or the sentence is dropped |
| The email ends without asking for anything | A closing request that fits the email type is added |
| Figures you gave yourself flagged as "unsupported" | Numbers from your own goal, points or the email you're replying to are allowed |

## Getting started

```bash
git clone https://github.com/Gagandeep254/ai-email-generator.git
cd ai-email-generator
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

copy .env.example .env          # macOS/Linux: cp .env.example .env
```

To run it locally with Ollama:

```bash
ollama pull qwen2.5:1.5b
```

```env
OLLAMA_MODEL=qwen2.5:1.5b
LLM_PROVIDERS=ollama
LLM_TIMEOUT_SECONDS=300
```

| How to use it | Command |
|---|---|
| Web app | `streamlit run app/streamlit_app.py` and open http://localhost:8501 |
| REST API | `email-agent-api`, docs at http://localhost:8000/docs |
| Command line | `email-agent "Ask Sarah for a budget meeting" -p "We are over budget" -p "I'm free Tuesday" --to "Sarah" --from "Your Name"` |
| Reply to an email | `email-agent "Confirm the new deadline" --reply-to their-email.txt --tone concise` |
| Docker | `docker compose up --build` (UI on 8501, API on 8000) |

The web app shows each variation as an email preview next to copy boxes for the subject and
message, an "Open in email app" button that fills in a new email for you, and the full
quality report.

## API

```bash
curl -X POST http://localhost:8000/generate \
  -H "Content-Type: application/json" \
  -d '{"purpose": "Ask Sarah for a meeting about the Q3 budget",
       "points": ["We are 10% over budget", "I have two options", "I am free Tuesday"],
       "recipient_name": "Sarah", "sender_name": "Your Name", "tone": "friendly"}'
```

| Field | Default | Notes |
|---|---|---|
| `purpose` | required | what the email should achieve |
| `points` | `[]` | key points that must be covered (up to 10) |
| `email_type` | `auto` | `cold-outreach`, `follow-up`, `job-application`, `request`, `meeting`, `thank-you`, `apology`, `announcement`, `reply` |
| `recipient_name` / `recipient_role` | `""` | used for the greeting |
| `sender_name` / `sender_role` | `""` | used for the sign-off |
| `tone` | `friendly` | `formal`, `friendly`, `persuasive`, `apologetic`, `concise` |
| `length` | `medium` | `short`, `medium`, `long` |
| `variations` | `2` | 1–3 |
| `reply_to` | `""` | the email you're answering |
| `review` | `true` | run the editor review and revision |

Each email in the response has the `subject`, alternative subjects, `greeting`, `body`,
`sign_off`, the complete `text`, a `mailto` link and a `report` with the score, its
explanation, every check, and which key points were covered.

## Project structure

```
ai-email-generator/
├── src/email_agent/
│   ├── agent.py          # plan, write, polish, review, revise
│   ├── checks.py         # email rules, score and report
│   ├── text.py           # parsing, cleanup, greetings, sign-offs, placeholders
│   ├── prompts.py        # one prompt per role
│   ├── models.py         # request, email and report models
│   ├── api.py            # FastAPI app
│   ├── cli.py            # command line
│   ├── config.py         # provider settings
│   └── llm/              # provider clients, fallback chain, JSON parsing
├── app/streamlit_app.py  # web UI with email preview
├── tests/                # pytest suite, no API key needed
├── Dockerfile, docker-compose.yml
└── .github/workflows/ci.yml
```

## Tests

```bash
pytest -q
ruff check src tests app
```

There are 61 tests. They use a fake model that misbehaves on purpose: chatty "Sure! Here
is your email:" openers, its own greetings and `[Your Name]` signatures, dropped key
points, emails three times too long, an extender that just repeats the email back, broken
JSON, and "fixes" that make things worse. CI
runs them on Python 3.11 to 3.13.

## Limitations

- With a small local model on a CPU, each variation takes about a minute. A free Groq key
  makes it much faster and the writing noticeably better.
- The checks make sure the email is complete and well-formed. Whether the message is the
  right one to send is still your call, so read it first.

## What's next

- Gmail and Outlook drafts directly from the app
- A sequence mode for follow-ups spaced over several days
- Part of the upcoming **AI Integration Platform**, together with the Blog Writing Agent,
  LinkedIn Post Generator and AI App Builder

## Author

**Gagandeep Kaur**, AI/ML Engineer · [GitHub](https://github.com/Gagandeep254) ·
[LinkedIn](https://www.linkedin.com/in/gagandeep-kaur-a2784a354)

## License

[MIT](LICENSE)
