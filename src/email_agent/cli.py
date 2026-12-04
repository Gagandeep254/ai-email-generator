"""Command line: email-agent "Ask Sarah for a budget meeting" -p "first point" -p "second point"
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import get_args

from email_agent.agent import EmailAgent
from email_agent.llm import LLMError, build_llm
from email_agent.models import EmailRequest, EmailSet, EmailType, Length, Tone


def print_result(result: EmailSet) -> None:
    for i, email in enumerate(result.emails, start=1):
        best = "  (best)" if i - 1 == result.best else ""
        print(f"\n===== Variation {i}{best} =====\n")
        print(email.full_text)
        report = email.report
        if report is None:
            continue
        print(f"\n--- {report.words} words · score {report.score}/100 · "
              f"{'ready to send' if report.passed else 'NOT ready'}", file=sys.stderr)
        print(f"    {report.explanation}", file=sys.stderr)
        for check in report.checks:
            print(f"    [{check.status:7}] {check.name}: {check.detail}", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="email-agent", description=__doc__)
    parser.add_argument("purpose", help="what the email should achieve")
    parser.add_argument("-p", "--point", action="append", default=[],
                        help="a key point to cover (repeat for more)")
    parser.add_argument("--type", dest="email_type", default="auto",
                        choices=get_args(EmailType))
    parser.add_argument("--to", dest="recipient_name", default="")
    parser.add_argument("--to-role", dest="recipient_role", default="")
    parser.add_argument("--from", dest="sender_name", default="")
    parser.add_argument("--from-role", dest="sender_role", default="")
    parser.add_argument("--tone", default="friendly", choices=get_args(Tone))
    parser.add_argument("--length", default="medium", choices=get_args(Length))
    parser.add_argument("--variations", type=int, default=2, choices=[1, 2, 3])
    parser.add_argument("--reply-to", type=Path, help="text file with the email to answer")
    parser.add_argument("--no-review", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)

    req = EmailRequest(
        purpose=args.purpose, points=args.point, email_type=args.email_type,
        recipient_name=args.recipient_name, recipient_role=args.recipient_role,
        sender_name=args.sender_name, sender_role=args.sender_role, tone=args.tone,
        length=args.length, variations=args.variations,
        reply_to=args.reply_to.read_text(encoding="utf-8") if args.reply_to else "",
        review=not args.no_review,
    )
    try:
        agent = EmailAgent(build_llm(), progress=lambda m: print(f"· {m}", file=sys.stderr))
        result = agent.run(req)
    except LLMError as exc:
        sys.exit(f"error: {exc}")
    if args.json:
        print(result.model_dump_json(indent=2))
    else:
        print_result(result)


if __name__ == "__main__":
    main()
