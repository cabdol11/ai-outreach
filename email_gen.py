"""
AI Outreach System — Email Generator
Generates personalized cold emails for each qualified lead using Claude.
"""

import csv
import json
import os
import time
import anthropic
from config import (
    ANTHROPIC_API_KEY, LEADS_SCORED, OUTREACH_LOG,
    MIN_AI_SCORE, FROM_NAME, SCORE_BATCH_SIZE, SCORE_BATCH_DELAY
)

EMAIL_COLUMNS = [
    "place_id", "business_name", "address", "phone", "website",
    "rating", "review_count", "industry", "city", "scraped_at",
    "ai_score", "score_reason", "automation_type",
    "email_subject", "email_body", "generated_at"
]

EMAIL_PROMPT = """Write a cold email to {name}, a {industry} business in {city}, TN.

Their situation:
- Rating: {rating}/5 stars with {review_count} reviews
- Main automation opportunity: {automation_type}
- Why they need this: {score_reason}

Write from {sender_name}, an AI automation consultant.

Rules:
- Subject line: specific to their business, under 50 chars, no generic phrases
- Body: 4-6 sentences max. Be direct and specific.
- Lead with ONE specific pain point they actually face
- Mention ONE concrete result (time saved, bookings increased, etc.)
- Single clear CTA: 15-minute call this week
- No fluff, no "I hope this email finds you well", no buzzwords
- Sound like a human, not a marketing bot
- End with: P.S. one interesting specific fact about their industry automation

Return ONLY valid JSON with no additional text:
{{"subject": "<subject line>", "body": "<full email body with line breaks as \\n"}}"""


def _generate_email(client: anthropic.Anthropic, lead: dict) -> dict:
    """Call Claude to write a personalized cold email. Returns subject + body."""
    prompt = EMAIL_PROMPT.format(
        name=lead.get("business_name", ""),
        industry=lead.get("industry", ""),
        city=lead.get("city", ""),
        rating=lead.get("rating", "N/A"),
        review_count=lead.get("review_count", "0"),
        automation_type=lead.get("automation_type", "scheduling automation"),
        score_reason=lead.get("score_reason", ""),
        sender_name=FROM_NAME,
    )

    try:
        message = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}]
        )
        raw = message.content[0].text.strip()

        start = raw.find("{")
        end   = raw.rfind("}") + 1
        if start >= 0 and end > start:
            raw = raw[start:end]

        data = json.loads(raw)
        return {
            "email_subject": data.get("subject", ""),
            "email_body":    data.get("body", ""),
        }

    except (json.JSONDecodeError, Exception) as e:
        return {"email_subject": "", "email_body": f"error: {e}"}


def _load_scored_leads() -> list:
    if not os.path.exists(LEADS_SCORED):
        print(f"✗ {LEADS_SCORED} not found. Run scorer first.")
        return []
    with open(LEADS_SCORED, newline="", encoding="utf-8") as f:
        return [
            row for row in csv.DictReader(f)
            if int(row.get("ai_score", 0)) >= MIN_AI_SCORE
        ]


def _load_already_generated() -> set:
    if not os.path.exists(OUTREACH_LOG):
        return set()
    with open(OUTREACH_LOG, newline="", encoding="utf-8") as f:
        return {row["place_id"] for row in csv.DictReader(f) if row.get("place_id")}


def _save_generated(leads: list):
    from datetime import datetime
    file_exists = os.path.exists(OUTREACH_LOG)
    with open(OUTREACH_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=EMAIL_COLUMNS)
        if not file_exists:
            writer.writeheader()
        for lead in leads:
            row = {col: lead.get(col, "") for col in EMAIL_COLUMNS}
            row["generated_at"] = datetime.now().isoformat()
            writer.writerow(row)


def run_email_gen():
    """Generate personalized cold emails for all qualified, un-emailed leads."""
    if not ANTHROPIC_API_KEY:
        print("✗ ANTHROPIC_API_KEY not set.")
        return 0

    qualified   = _load_scored_leads()
    already_gen = _load_already_generated()
    to_generate = [l for l in qualified if l.get("place_id") not in already_gen]

    if not to_generate:
        print("  No new leads to generate emails for.")
        return 0

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    total  = len(to_generate)
    done   = 0

    print(f"\n  Generating emails for {total} qualified leads...\n")

    for i in range(0, total, SCORE_BATCH_SIZE):
        batch        = to_generate[i : i + SCORE_BATCH_SIZE]
        batch_result = []

        for j, lead in enumerate(batch):
            global_idx = i + j + 1
            email_data = _generate_email(client, lead)
            full_lead  = {**lead, **email_data}
            batch_result.append(full_lead)
            done += 1

            subj = email_data.get("email_subject", "")[:50]
            print(
                f"  [{global_idx:04d}/{total}] "
                f"{lead.get('business_name','?')[:30]:<30}  "
                f"→ \"{subj}\""
            )

        _save_generated(batch_result)

        if i + SCORE_BATCH_SIZE < total:
            time.sleep(SCORE_BATCH_DELAY)

    print(f"\n  Email generation complete.")
    print(f"  Generated: {done}")
    print(f"  Saved to:  {OUTREACH_LOG}")
    return done


if __name__ == "__main__":
    run_email_gen()
