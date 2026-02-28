"""
AI Outreach System — Email Sender
Sends personalized cold emails via SendGrid with rate limiting and CAN-SPAM compliance.
"""

import csv
import os
import random
import time
from datetime import datetime, date
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail, Email, To, Content
from config import (
    SENDGRID_API_KEY, FROM_EMAIL, FROM_NAME, REPLY_TO, YOUR_ADDRESS,
    OUTREACH_LOG, MAX_EMAILS_PER_DAY, SEND_DELAY_MIN, SEND_DELAY_MAX
)

SEND_COLUMNS = [
    "place_id", "business_name", "city", "industry", "ai_score",
    "email_subject", "sent_at", "status", "sendgrid_message_id"
]

SEND_LOG = "data/send_log.csv"

UNSUBSCRIBE_FOOTER = """

---
You're receiving this because your business appeared in a local search.
To opt out of future messages, reply with "UNSUBSCRIBE".
{sender} | {address}
""".strip()


def _load_ready_to_send() -> list:
    """Load leads with emails generated but not yet sent."""
    if not os.path.exists(OUTREACH_LOG):
        print(f"✗ {OUTREACH_LOG} not found. Run email_gen first.")
        return []

    already_sent = _load_sent_ids()

    leads = []
    with open(OUTREACH_LOG, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pid = row.get("place_id", "")
            subj = row.get("email_subject", "").strip()
            body = row.get("email_body", "").strip()
            email = row.get("website", "")  # placeholder — real systems use found email

            # Only include leads with generated content, not already sent
            if pid and subj and body and pid not in already_sent:
                leads.append(row)
    return leads


def _load_sent_ids() -> set:
    if not os.path.exists(SEND_LOG):
        return set()
    with open(SEND_LOG, newline="", encoding="utf-8") as f:
        return {row["place_id"] for row in csv.DictReader(f) if row.get("place_id")}


def _count_sent_today() -> int:
    if not os.path.exists(SEND_LOG):
        return 0
    today = date.today().isoformat()
    with open(SEND_LOG, newline="", encoding="utf-8") as f:
        return sum(
            1 for row in csv.DictReader(f)
            if row.get("sent_at", "").startswith(today)
            and row.get("status") == "sent"
        )


def _append_send_log(entries: list):
    file_exists = os.path.exists(SEND_LOG)
    with open(SEND_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=SEND_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(entries)


def _build_body(lead: dict) -> str:
    """Append CAN-SPAM footer to the generated email body."""
    body = lead.get("email_body", "")
    footer = UNSUBSCRIBE_FOOTER.format(
        sender=FROM_NAME,
        address=YOUR_ADDRESS,
    )
    return f"{body}\n\n{footer}"


def _send_email(sg: SendGridAPIClient, lead: dict, to_email: str) -> tuple:
    """
    Send one email via SendGrid.
    Returns (status: str, message_id: str)
    """
    body = _build_body(lead)

    message = Mail(
        from_email=Email(FROM_EMAIL, FROM_NAME),
        to_emails=To(to_email),
        subject=lead.get("email_subject", ""),
    )
    message.content = [Content("text/plain", body)]

    if REPLY_TO:
        message.reply_to = Email(REPLY_TO)

    try:
        response = sg.send(message)
        msg_id   = response.headers.get("X-Message-Id", "")
        if response.status_code in (200, 202):
            return "sent", msg_id
        else:
            return f"error_{response.status_code}", ""
    except Exception as e:
        return f"error: {str(e)[:80]}", ""


def run_sender(to_email_override: str = None, dry_run: bool = False):
    """
    Send cold emails to qualified leads.

    Args:
        to_email_override: Route ALL emails to this address (for testing).
        dry_run: Print emails without sending.
    """
    if not dry_run and not SENDGRID_API_KEY:
        print("✗ SENDGRID_API_KEY not set.")
        return 0

    if not FROM_EMAIL:
        print("✗ FROM_EMAIL not set.")
        return 0

    leads       = _load_ready_to_send()
    sent_today  = _count_sent_today()
    remaining   = MAX_EMAILS_PER_DAY - sent_today

    if not leads:
        print("  No leads ready to send.")
        return 0

    if remaining <= 0:
        print(f"  Daily limit reached ({MAX_EMAILS_PER_DAY}/day). Try again tomorrow.")
        return 0

    to_send = leads[:remaining]
    total   = len(to_send)

    if dry_run:
        print(f"\n  [DRY RUN] Would send {total} emails (showing first 3):\n")
        for lead in to_send[:3]:
            print(f"  To:      {lead.get('business_name')} ({lead.get('city')})")
            print(f"  Subject: {lead.get('email_subject')}")
            print(f"  Body:\n{lead.get('email_body')[:300]}...\n")
            print("  " + "-" * 60)
        return 0

    sg   = SendGridAPIClient(SENDGRID_API_KEY)
    sent = 0
    log  = []

    print(f"\n  Sending {total} emails (limit: {MAX_EMAILS_PER_DAY}/day, {sent_today} sent today)...\n")

    for i, lead in enumerate(to_send):
        dest = to_email_override or lead.get("website", "")

        if not dest or "@" not in dest:
            print(f"  [{i+1:04d}/{total}] ✗ SKIP {lead.get('business_name','?')[:30]} — no email address")
            log.append({
                "place_id":           lead.get("place_id", ""),
                "business_name":      lead.get("business_name", ""),
                "city":               lead.get("city", ""),
                "industry":           lead.get("industry", ""),
                "ai_score":           lead.get("ai_score", ""),
                "email_subject":      lead.get("email_subject", ""),
                "sent_at":            datetime.now().isoformat(),
                "status":             "skipped_no_email",
                "sendgrid_message_id": "",
            })
            continue

        status, msg_id = _send_email(sg, lead, dest)
        now            = datetime.now().isoformat()

        flag = "✓" if status == "sent" else "✗"
        print(
            f"  [{i+1:04d}/{total}] {flag} "
            f"{lead.get('business_name','?')[:35]:<35} "
            f"→ {dest[:30]}  [{status}]"
        )

        log.append({
            "place_id":           lead.get("place_id", ""),
            "business_name":      lead.get("business_name", ""),
            "city":               lead.get("city", ""),
            "industry":           lead.get("industry", ""),
            "ai_score":           lead.get("ai_score", ""),
            "email_subject":      lead.get("email_subject", ""),
            "sent_at":            now,
            "status":             status,
            "sendgrid_message_id": msg_id,
        })

        if status == "sent":
            sent += 1

        # Rate limiting — random delay between sends
        if i < total - 1:
            delay = random.uniform(SEND_DELAY_MIN, SEND_DELAY_MAX)
            time.sleep(delay)

    _append_send_log(log)

    print(f"\n  Send complete.")
    print(f"  Sent:    {sent}/{total}")
    print(f"  Today's total: {sent_today + sent}/{MAX_EMAILS_PER_DAY}")
    print(f"  Log:     {SEND_LOG}")
    return sent


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Preview without sending")
    parser.add_argument("--to", metavar="EMAIL", help="Route all emails to this address (testing)")
    args = parser.parse_args()
    run_sender(to_email_override=args.to, dry_run=args.dry_run)
