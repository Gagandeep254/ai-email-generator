from email_agent import text as tx


def test_subject_greeting_and_signature_are_separated():
    raw = ("Here is your email:\n\nSubject: **Quick follow-up on the Q3 budget**\n\n"
           "Hi Sarah,\n\nI wanted to follow up on our meeting. Thanks for your help!\n\n"
           "Could we meet on Friday?\n\nBest regards,\n[Your Name]\nFinance team")
    subject, body = tx.parse_email(raw)
    assert subject == "Quick follow-up on the Q3 budget"
    assert body == ("I wanted to follow up on our meeting. Thanks for your help!\n\n"
                    "Could we meet on Friday?")


def test_inline_greeting_is_removed_but_content_kept():
    subject, body = tx.parse_email("Subject: Budget\n\nHi Sarah, the budget is ready.\n\n"
                                   "Thanks,\nRaj")
    assert body == "The budget is ready."


def test_body_sentences_that_start_like_a_sign_off_are_kept():
    _, body = tx.parse_email("Subject: x y z\n\nThe report is attached.\n\n"
                             "Thank you for your patience with this.")
    assert body.endswith("Thank you for your patience with this.")


def test_markdown_is_removed_and_bullets_normalized():
    _, body = tx.parse_email("Subject: a b c\n\n**Important:** see `notes`.\n\n"
                             "* first\n* second")
    assert "**" not in body and "`" not in body
    assert "- first\n- second" in body


def test_placeholders_are_found():
    found = tx.find_placeholders("Meet on [date] at {{time}} with XXX, TBD. Send <Name>.")
    assert found == ["<Name>", "TBD", "XXX", "[date]", "{{time}}"]
    assert tx.find_placeholders("The [Q3] report") == ["[Q3]"]
    assert tx.find_placeholders("All clear here.") == []


def test_greeting_and_sign_off_follow_tone_and_names():
    assert tx.greeting("Dr. Sarah Johnson", "", "friendly") == "Hi Sarah,"
    assert tx.greeting("Sarah Johnson", "", "formal") == "Dear Sarah Johnson,"
    assert tx.greeting("", "hiring manager", "formal") == "Dear Hiring Manager,"
    assert tx.greeting("", "", "friendly") == "Hi there,"
    assert tx.sign_off("Gagandeep Kaur", "AI/ML Engineer", "formal") == \
        "Kind regards,\nGagandeep Kaur\nAI/ML Engineer"
    assert tx.sign_off("", "", "concise") == "Thanks,"


def test_cut_off_tail_and_repeated_sentences():
    assert tx.drop_incomplete_tail("Full one.\n\nAnother. And a cut off") == \
        "Full one.\n\nAnother."
    repeated = ("We are over budget this month.\n\nWe are over budget this month. Sorry."
                "\n\nCan we talk?")
    assert tx.drop_repeated_sentences(repeated).count("over budget") == 1


def test_point_coverage_handles_plurals_and_stopwords():
    body = "I prepared two options that reduce our spending."
    assert tx.point_coverage("Two options to reduce spending", body) == 1.0
    assert tx.point_coverage("Meeting on Friday", body) == 0.0


def test_clean_subject():
    assert tx.clean_subject('1. "Subject: Budget review next week."') == "Budget review next week"


def test_filler_openers_and_near_duplicate_sentences_are_removed():
    body = ("I hope this finds you well. I prepared two options to cut our cloud "
            "costs and I am free on Tuesday or Thursday afternoon.\n\n"
            "I am free Tuesday or Thursday afternoon and I prepared two options to cut "
            "cloud costs for us.\n\nCould we meet this week?")
    cleaned = tx.drop_repeated_sentences(body)
    assert "finds you well" not in cleaned
    assert cleaned.count("two options") == 1
    assert cleaned.endswith("Could we meet this week?")


def test_wall_of_text_is_split():
    wall = " ".join(f"Sentence number {i} explains one more detail here." for i in range(12))
    parts = tx.split_long(wall)
    assert len(parts) >= 3 and all(tx.count_words(p) <= 60 for p in parts)


def test_placeholders_are_filled_or_their_sentence_dropped():
    body = ("I would love to join [Company Name] as an engineer. Sincerely, [Your Name].\n\n"
            "We could meet on [Date] to talk. I built a blog agent.\n\nCould we talk?")
    fixed = tx.fill_placeholders(body, sender_name="Gagandeep Kaur")
    assert "your company" in fixed and "Gagandeep Kaur" in fixed
    assert "[Date]" not in fixed and "I built a blog agent." in fixed
    assert tx.find_placeholders(fixed) == []
    kept = tx.fill_placeholders("The demo is on [Date].\n\nOk?", keep=lambda s: "demo" in s)
    assert "[Date]" in kept


def test_only_new_sentences_of_an_addition_are_kept():
    body = "Wednesday works for the demo.\n\nThe report will include the cost breakdown."
    echo = "The report will include the cost breakdown. Wednesday works for the demo."
    assert tx.novel_sentences(echo, body) == ""
    mixed = echo + " I will send the slides a day early so your team can review them."
    assert tx.novel_sentences(mixed, body) == ("I will send the slides a day early so your "
                                                "team can review them.")
    assert tx.strip_vocative("Priya, the report is ready.", "Priya") == "The report is ready."


def test_repeated_subject_and_greeting_from_a_revision_are_removed():
    raw = ("Subject: Cloud budget meeting\n\nSubject: Request for a meeting\n\n"
           "Dear Sarah Johnson,\n\nOur cloud costs are over budget.\n\nCan we meet?")
    subject, body = tx.parse_email(raw)
    assert subject == "Cloud budget meeting"
    assert body == "Our cloud costs are over budget.\n\nCan we meet?"
    assert tx.clean_subject("confirm new deadline") == "Confirm new deadline"
