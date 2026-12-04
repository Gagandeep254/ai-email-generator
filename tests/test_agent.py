import json
from urllib.parse import unquote

from email_agent.agent import EmailAgent
from email_agent.models import LENGTH_RANGES, EmailRequest
from tests.fakes import ASK, POINTS, SUBJECT, BrokenLLM, FakeLLM, body_text, written


def run(llm, **request):
    request.setdefault("purpose", "Ask Sarah for a meeting about the Q3 cloud budget")
    request.setdefault("points", POINTS)
    request.setdefault("recipient_name", "Sarah Johnson")
    request.setdefault("sender_name", "Gagandeep Kaur")
    return EmailAgent(llm).run(EmailRequest(**request))


def test_happy_path_produces_ready_emails():
    llm = FakeLLM()
    result = run(llm, variations=2)
    assert len(result.emails) == 2 and result.email_type == "meeting"
    for email in result.emails:
        report = email.report
        assert report.passed, report.failed_checks
        assert email.greeting == "Hi Sarah," and email.sign_off.endswith("Gagandeep Kaur")
        assert email.subject == SUBJECT
        assert report.editor_final.score is not None
    assert llm.roles()[0] == "planner"


def test_every_length_lands_in_range():
    for length, (lo, hi) in LENGTH_RANGES.items():
        email = run(FakeLLM(), length=length, variations=1).emails[0]
        assert lo <= email.word_count <= hi, (length, email.word_count)


def test_model_greeting_signature_and_placeholders_are_replaced():
    def messy(lo, hi, seed):
        return ("Sure! Here is your email:\n\n" + written((lo + hi) // 2, seed)
                .replace("Subject:", "**Subject:**")
                .replace(POINTS[0], "Dear Sarah,\n\n" + POINTS[0], 1)
                + "\n\nWarm regards,\n[Your Name]\n[Your Title]")
    email = run(FakeLLM(writer=messy), variations=1, review=False).emails[0]
    assert "[Your" not in email.full_text and "Dear Sarah" not in email.body
    assert email.text.count("Sarah") == 1
    assert email.report.passed


def test_missing_key_point_is_added_before_the_ask():
    llm = FakeLLM(writer=lambda lo, hi, seed: "Subject: " + SUBJECT + "\n\n"
                  + body_text((lo + hi) // 2, seed, points=POINTS[1:]))
    email = run(llm, variations=1, review=False).emails[0]
    assert "points" in llm.roles()
    assert email.report.points_missing == []
    assert email.body.rstrip().endswith(ASK)


def test_long_email_is_condensed_and_short_one_extended():
    long_llm = FakeLLM(writer=lambda lo, hi, seed: written(hi * 3, seed))
    email = run(long_llm, variations=1, review=False).emails[0]
    assert "condenser" in long_llm.roles() and email.report.passed
    short_llm = FakeLLM(writer=lambda lo, hi, seed: written(lo // 3 + 20, seed))
    email = run(short_llm, variations=1, review=False).emails[0]
    assert "extender" in short_llm.roles() and email.report.passed


def test_model_that_will_not_shorten_is_trimmed_keeping_points_and_ask():
    llm = FakeLLM(writer=lambda lo, hi, seed: written(hi * 3, seed), obey_resize=False)
    email = run(llm, variations=1, review=False).emails[0]
    report = email.report
    assert report.min_words <= email.word_count <= report.max_words
    assert report.points_missing == [] and email.body.rstrip().endswith(ASK)


def test_bad_subject_is_replaced_by_a_better_option():
    llm = FakeLLM(writer=lambda lo, hi, seed: written((lo + hi) // 2, seed)
                  .replace(SUBJECT, "URGENT!!! BUDGET"))
    email = run(llm, variations=1, review=False).emails[0]
    assert email.subject == SUBJECT
    assert "URGENT!!! BUDGET" in email.subject_alternatives


def test_variation_count_met_even_if_planner_fails():
    result = run(FakeLLM(planner=["nope", "still nope"]), variations=3)
    assert len(result.emails) == 3
    assert len({e.approach for e in result.emails}) == 3
    assert result.email_type == "request"


def test_reply_mode_detects_type_and_passes_the_original():
    llm = FakeLLM(planner=['{"type": "auto", "approaches": []}'] * 2)
    original = "Hi, can you send me the budget options before Friday?"
    result = run(llm, variations=1, reply_to=original, review=False)
    assert result.email_type == "reply"
    writer_user = next(c[2] for c in llm.calls if c[0] == "writer")
    assert "before Friday" in writer_user


def test_review_and_revision():
    llm = FakeLLM()
    report = run(llm, variations=1).emails[0].report
    assert report.revised
    assert report.editor_draft.score == 6 and report.editor_final.score == 8
    revise_prompt = next(c[2] for c in llm.calls if c[0] == "reviser")
    assert "Make the request in the last paragraph more specific" in revise_prompt


def test_worse_revision_is_rejected():
    llm = FakeLLM(reviser=lambda system, user: "Ok.", obey_resize=False)
    email = run(llm, variations=1).emails[0]
    assert not email.report.revised and "original kept" in email.report.revision_note
    assert email.report.passed


def test_review_uses_json_mode_and_survives_broken_json():
    broken = ('{"criteria": {"clarity": 8, "tone": 8, "completeness": 8, "politeness": 8, '
              '"call_to_action": 8, "grammar": 8,}, "summary": "ok"')
    llm = FakeLLM(critic=broken, final_critic=broken)
    email = run(llm, variations=1).emails[0]
    assert email.report.editor_draft.score == 8
    assert all(c[3]["json_mode"] for c in llm.calls if c[0] in ("critic", "planner"))


def test_failed_review_never_loses_the_email():
    email = run(BrokenLLM("critic"), variations=1).emails[0]
    assert email.body and email.report.editor_final.score is None
    assert email.report.score <= 89


def test_output_is_capped_by_length():
    llm = FakeLLM()
    run(llm, variations=1, length="short", review=False)
    run(llm, variations=1, length="long", review=False)
    caps = [c[3]["max_tokens"] for c in llm.calls if c[0] == "writer"]
    assert caps[0] < caps[1] < 800


def test_mailto_link_and_json():
    email = run(FakeLLM(), variations=1).emails[0]
    assert unquote(email.mailto).startswith(f"mailto:?subject={SUBJECT}&body=Hi Sarah,")
    data = json.loads(run(FakeLLM(), variations=1).model_dump_json())
    assert data["emails"][0]["full_text"].startswith("Subject: ")


def test_echoing_extender_gets_a_second_try_and_short_email_reaches_the_minimum():
    llm = FakeLLM(writer=lambda lo, hi, seed: written(20, seed, points=POINTS[:1]),
                  obey_resize=False)
    result = run(llm, length="short", variations=1, review=False, points=POINTS[:1])
    email = result.emails[0]
    assert llm.roles().count("extender") >= 2
    assert email.report.words >= LENGTH_RANGES["short"][0]
    assert email.body.rstrip().endswith("?") or "let me know" in email.body.lower()


def test_fallback_subject_never_ends_mid_phrase():
    req = EmailRequest(purpose="Reply to the client and confirm the new deadline",
                       points=["Wednesday works for the demo"])
    assert EmailAgent.fallback_subject(req, "reply") == "Re: Wednesday works for the demo"
    req = EmailRequest(purpose="Reply to the client and confirm the new deadline")
    subject = EmailAgent.fallback_subject(req, "reply")
    assert subject == "Confirm the new deadline"
    req = EmailRequest(purpose="Apply for the Junior AI Engineer role",
                       points=["I wrote automated tests and set up CI on GitHub"])
    subject = EmailAgent.fallback_subject(req, "job-application")
    assert subject == "Application for the Junior AI Engineer role"


def test_subject_about_the_goal_beats_a_side_detail():
    best = EmailAgent.best_subject(["The automated tests set up on GitHub",
                                    "Application for the Junior AI Engineer role"],
                                   "Apply for the Junior AI Engineer role at the company")
    assert best == "Application for the Junior AI Engineer role"
