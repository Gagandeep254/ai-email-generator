"""Streamlit UI for the AI Email Generator.  Run:  streamlit run app/streamlit_app.py"""

from __future__ import annotations

import html
import logging
from typing import get_args

import streamlit as st

from email_agent.agent import EmailAgent
from email_agent.config import provider_specs
from email_agent.llm import LLMError, build_llm
from email_agent.models import Email, EmailRequest, EmailSet, EmailType, Length, Tone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

st.set_page_config(page_title="AI Email Generator", page_icon="✉️", layout="wide")

STATUS_ICON = {"Passed": "✅", "Failed": "❌", "Warning": "⚠️"}
CRITERIA_LABELS = {"clarity": "Clarity", "tone": "Tone", "completeness": "Completeness",
                   "politeness": "Politeness", "call_to_action": "Next step",
                   "grammar": "Grammar"}
TYPE_LABELS = {"auto": "Auto (detect from the goal)", "cold-outreach": "Cold outreach",
               "follow-up": "Follow-up", "job-application": "Job application",
               "request": "Request", "meeting": "Meeting request", "thank-you": "Thank you",
               "apology": "Apology", "announcement": "Announcement",
               "reply": "Reply to an email"}
LENGTH_LABELS = {"short": "Short (50-120 words)", "medium": "Medium (120-220)",
                 "long": "Long (220-350)"}

CARD_CSS = """
<style>
.mail-card {border: 1px solid #dadce0; border-radius: 10px; background: #fff;
            color: #202124; max-width: 640px;
            font-family: -apple-system, system-ui, "Segoe UI", Roboto, sans-serif;}
.mail-head {padding: 12px 16px; border-bottom: 1px solid #eee;}
.mail-subject {font-size: 18px; font-weight: 600; margin-bottom: 6px;}
.mail-meta {font-size: 13px; color: #5f6368;}
.mail-body {padding: 14px 16px; font-size: 14px; line-height: 1.5; white-space: pre-wrap;}
</style>
"""


def md_table(header: list[str], rows: list[list[str]]) -> str:
    def cell(value: object) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def card(email: Email, req: EmailRequest) -> str:
    to = ", ".join(x for x in (req.recipient_name, req.recipient_role) if x) or "Recipient"
    sender = req.sender_name or "Me"
    return (f'<div class="mail-card"><div class="mail-head">'
            f'<div class="mail-subject">{html.escape(email.subject)}</div>'
            f'<div class="mail-meta">From: {html.escape(sender)} · To: {html.escape(to)}</div>'
            f'</div><div class="mail-body">{html.escape(email.text)}</div></div>')


def show_report(email: Email) -> None:
    report = email.report
    if report is None:
        return
    st.markdown(f"**Score: {report.score}/100**: {report.explanation}")
    rows = [[f"{STATUS_ICON[c.status]} {c.status}", c.name, f"{c.points}/{c.max_points}",
             c.detail] for c in report.checks]
    st.markdown(md_table(["Status", "Check", "Points", "Details"], rows))
    if report.points_covered or report.points_missing:
        st.markdown("**Key points**")
        st.markdown("\n".join([f"- ✅ {p}" for p in report.points_covered]
                              + [f"- ❌ {p}" for p in report.points_missing]))
    final, draft = report.editor_final, report.editor_draft
    if final is not None and final.criteria:
        st.markdown("**Editor review**")
        rows = [[CRITERIA_LABELS.get(k, k), f"{draft.criteria.get(k, '–') if draft else '–'}",
                 f"{v}/10"] for k, v in final.criteria.items()]
        st.markdown(md_table(["Criterion", "Draft", "Final"], rows))
        if final.summary:
            st.caption(final.summary)
    elif final is not None and final.note:
        st.caption(f"Editor review unavailable: {final.note}")
    if report.revision_note:
        st.caption(("Revised: " if report.revised else "Revision: ") + report.revision_note)


def show_result(result: EmailSet) -> None:
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    st.caption(f"Email type: {TYPE_LABELS.get(result.email_type, result.email_type)}")
    if not result.distinct:
        st.warning(f"The variations are quite similar (overlap {result.similarity:.0%}).")
    tabs = st.tabs([f"Variation {i}" + (" ⭐" if i - 1 == result.best else "")
                    for i in range(1, len(result.emails) + 1)])
    for i, (tab, email) in enumerate(zip(tabs, result.emails, strict=True)):
        with tab:
            report = email.report
            m1, m2, m3 = st.columns(3)
            m1.metric("Score", f"{report.score}/100" if report else "–")
            m2.metric("Words", email.word_count)
            m3.metric("Status", "Ready to send" if report and report.passed else "Needs work")
            st.caption(f"Approach: {email.approach}")
            left, right = st.columns([1, 1])
            with left:
                st.markdown(card(email, result.request), unsafe_allow_html=True)
                if email.subject_alternatives:
                    st.caption("Other subject lines: " + " · ".join(email.subject_alternatives))
            with right:
                st.markdown("**Subject**")
                st.code(email.subject, language=None)
                st.markdown("**Message**")
                st.code(email.text, language=None, wrap_lines=True)
                b1, b2 = st.columns(2)
                b1.link_button("Open in email app", email.mailto)
                b2.download_button("Download .txt", email.full_text,
                                   file_name=f"email-{i + 1}.txt", key=f"dl-{i}")
            with st.expander("Quality report", expanded=False):
                show_report(email)


st.title("✉️ AI Email Generator")
st.caption("Turns a goal and a few bullet points into clear, ready-to-send emails: plans "
           "different approaches, checks every key point is covered, and has an AI editor "
           "review the result.")

with st.sidebar:
    st.header("LLM providers")
    specs = provider_specs()
    if specs:
        for spec in specs:
            st.write(f"✅ **{spec.name}**  {spec.model or '(auto model)'}")
        st.caption("Tried in this order; the next one is used if one fails.")
    else:
        st.error("No provider configured. Copy `.env.example` to `.env` and set "
                 "`OLLAMA_MODEL` (local) or a Groq / Gemini key.")

with st.form("email"):
    purpose = st.text_input("What should this email achieve?",
                            placeholder="Ask Sarah for a 20-minute call about the Q3 budget")
    points = st.text_area("Key points (one per line)", height=110,
                          placeholder="We are 10% over budget on cloud costs\n"
                                      "I have two options to reduce it\n"
                                      "I'm free Tuesday or Thursday afternoon")
    with st.expander("Replying to an email? Paste it here (optional)"):
        reply_to = st.text_area("Original email", height=140, label_visibility="collapsed")
    c1, c2, c3, c4 = st.columns(4)
    recipient_name = c1.text_input("Recipient name", placeholder="Sarah Johnson")
    recipient_role = c2.text_input("Recipient role", placeholder="Finance manager")
    sender_name = c3.text_input("Your name", value="Gagandeep Kaur")
    sender_role = c4.text_input("Your role", placeholder="AI/ML Engineer")
    c5, c6, c7, c8 = st.columns(4)
    email_type = c5.selectbox("Type", get_args(EmailType), format_func=lambda t: TYPE_LABELS[t])
    tone = c6.selectbox("Tone", get_args(Tone), index=1)
    length = c7.selectbox("Length", get_args(Length), index=1,
                          format_func=lambda v: LENGTH_LABELS[v])
    variations = c8.select_slider("Variations", [1, 2, 3], value=2)
    review = st.checkbox("Editor review", value=True)
    submitted = st.form_submit_button("Write email", type="primary", disabled=not specs)

if submitted:
    if len(purpose.strip()) < 3:
        st.warning("Please describe what the email should achieve.")
        st.stop()
    req = EmailRequest(
        purpose=purpose, points=points.splitlines()[:10], email_type=email_type,
        recipient_name=recipient_name, recipient_role=recipient_role,
        sender_name=sender_name, sender_role=sender_role, tone=tone, length=length,
        variations=variations, reply_to=reply_to, review=review)
    with st.status("Agent is working...", expanded=True) as status:
        try:
            result = EmailAgent(build_llm(), progress=st.write).run(req)
        except LLMError as exc:
            status.update(label="Generation failed", state="error")
            st.error(str(exc))
            st.stop()
        status.update(label=f"Done: {len(result.emails)} variation(s)", state="complete",
                      expanded=False)
    st.session_state["result"] = result

if "result" in st.session_state:
    show_result(st.session_state["result"])
