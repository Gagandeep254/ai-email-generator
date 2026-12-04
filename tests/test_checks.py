from email_agent import checks
from email_agent import text as tx
from email_agent.models import EditorReview, Email, EmailRequest
from tests.fakes import POINTS, SUBJECT, body_text

REQ = EmailRequest(purpose="Ask Sarah for a budget meeting", points=POINTS,
                   recipient_name="Sarah Johnson", sender_name="Gagandeep Kaur")


def make(body: str, subject: str = SUBJECT, req: EmailRequest = REQ) -> Email:
    return Email(approach="a", subject=subject, body=body,
                 greeting=tx.greeting(req.recipient_name, req.recipient_role, req.tone),
                 sign_off=tx.sign_off(req.sender_name, req.sender_role, req.tone))


def by_name(email: Email, req: EmailRequest = REQ) -> dict:
    return {c.name: c for c in checks.run_checks(email, req)}


def test_good_email_passes_every_check():
    result = by_name(make(body_text(170, 1)))
    assert [n for n, c in result.items() if not c.passed] == []


def test_subject_rules():
    assert checks.subject_problems(SUBJECT) == []
    assert checks.subject_problems("") == ["missing"]
    assert "mostly capital letters" in checks.subject_problems("URGENT BUDGET MEETING TODAY")
    assert any("spam" in p for p in checks.subject_problems("Act now: free budget review"))
    assert any("characters" in p for p in checks.subject_problems("word " * 15))
    assert any("placeholder" in p for p in checks.subject_problems("Meeting on [date] ok"))


def test_length_and_missing_points_fail():
    short = by_name(make(body_text(30, 1)))
    assert not short["Length fits the chosen size"].passed
    missing = by_name(make(body_text(170, 1, points=POINTS[:1])))
    check = missing["Covers every key point"]
    assert not check.passed and "2/3 covered" in check.detail  # the ask covers point 3


def test_placeholders_and_markdown_fail():
    result = by_name(make(body_text(170, 1) + "\n\nSee you on [date]. **Thanks**"))
    assert not result["No unfilled placeholders"].passed
    assert not result["No Markdown symbols"].passed


def test_name_checks_follow_the_request():
    email = make(body_text(170, 1)).model_copy(update={"greeting": "Hi there,",
                                                       "sign_off": "Best,"})
    result = by_name(email)
    assert not result["Greets the recipient by name"].passed
    assert not result["Signed with the sender's name"].passed
    anonymous = EmailRequest(purpose="x y z", points=POINTS)
    assert "Greets the recipient by name" not in by_name(email, anonymous)


def test_recommended_checks_are_warnings():
    body = ("I hope this email finds you well. " + body_text(170, 2, ask="Talk later.")
            + " Act now, it is guaranteed!!!")
    result = by_name(make(body))
    for name in ("Clear next step or request", "No filler phrases", "No spam trigger words"):
        assert result[name].status == "Warning", name


def test_formal_tone_check():
    req = REQ.model_copy(update={"tone": "formal"})
    casual = make(body_text(170, 3) + " Hey, that would be awesome!!", req=req)
    assert not by_name(casual, req)["Formal tone kept"].passed


def test_figures_from_the_users_points_are_not_claims():
    req = REQ.model_copy(update={"points": ["We are 10% over budget"]})
    ok = make("We are 10% over budget this quarter.\n\nCan we meet?", req=req)
    bad = make("Costs rose 45% last year.\n\nCan we meet?", req=req)
    assert by_name(ok, req)["No unsupported statistics"].passed
    assert not by_name(bad, req)["No unsupported statistics"].passed


def test_reply_check():
    req = REQ.model_copy(update={"reply_to": "Can you send the vendor contract and the "
                                             "invoice totals before Friday?"})
    answer = make("Here is the vendor contract. The invoice totals are attached too.\n\n"
                  "Anything else before Friday?", req=req)
    assert by_name(answer, req)["Responds to the original email"].passed


def test_score_blends_and_is_honest():
    email = make(body_text(170, 1))
    editor = EditorReview(score=8, criteria={"clarity": 8})
    report = checks.build_report(email, REQ, editor_draft=editor, editor_final=editor)
    assert report.score == round(0.7 * 100 + 0.3 * 80) and report.passed
    no_editor = checks.build_report(email, REQ.model_copy(update={"review": False}))
    assert no_editor.score == checks.CAP_WITH_PROBLEMS
    bad = checks.build_report(make(body_text(30, 1)), REQ, editor_final=EditorReview(
        score=10, criteria={"clarity": 10}))
    assert bad.score <= checks.CAP_WITH_PROBLEMS and not bad.passed
    assert report.points_missing == [] and len(report.points_covered) == 3


def test_request_in_the_middle_is_moved_to_the_end():
    body = ("Costs are up this quarter.\n\nCould we meet on Tuesday? Thanks! Additionally, "
            "a third option may help.\n\nIt combines the best of both.")
    moved = checks.move_ask_last(body)
    assert moved.endswith("Could we meet on Tuesday?")
    assert "Additionally, a third option may help." in moved
    done = "Costs are up.\n\nCould we meet on Tuesday?"
    assert checks.move_ask_last(done) == done


def test_missing_request_is_added_and_short_body_padded():
    from email_agent import text as tx
    body = "Wednesday works for the demo.\n\nThe report will include the cost breakdown."
    with_ask = checks.ensure_ask(body, "reply")
    assert checks.has_ask(with_ask) and with_ask.startswith(body)
    assert checks.ensure_ask(with_ask, "reply") == with_ask
    padded = checks.pad_to_minimum(with_ask, 40)
    assert tx.count_words(padded) >= 40
    assert padded.endswith(checks.CLOSERS["reply"])


def test_single_paragraph_is_padded_after_its_content_and_cliches_replaced():
    padded = checks.pad_to_minimum("Wednesday works for the demo. Let me know.", 20)
    assert padded.startswith("Wednesday works")
    assert checks.replace_cliches("Please reply at your earliest convenience.") == \
        "Please reply."
