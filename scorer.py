"""
AI Outreach System — Lead Scorer
Scores each lead 1-10 for AI automation potential using Claude.
"""

import csv
import json
import os
import time
import anthropic
from config import (
    ANTHROPIC_API_KEY, LEADS_RAW, LEADS_SCORED,
    MIN_AI_SCORE, SCORE_BATCH_SIZE, SCORE_BATCH_DELAY
)

SCORED_COLUMNS = [
    "place_id", "business_name", "address", "phone", "website",
    "rating", "review_count", "industry", "city", "scraped_at",
    "ai_score", "score_reason", "automation_type"
]

SCORE_PROMPT = """Given this business:
- Name: {name}
- Industry: {industry}
- City: {city}, TN
- Rating: {rating}
- Review count: {review_count}

Score their AI automation potential from 1-10.

Consider:
- High review volume (100+) = strong scheduling/review management needs
- Service businesses (HVAC, plumbing, electrical, roofing) = dispatch/booking automation
- Restaurants = reservation, ordering, and waitlist automation
- Retail = inventory tracking and customer service automation
- Medical/Legal = appointment booking, intake forms, follow-up automation
- High rating (4.5+) with many reviews = established business, can afford/benefit from automation
- Low review count = less established, lower priority

Return ONLY a valid JSON object with no additional text:
{{"score": <1-10 integer>, "reason": "<one sentence>", "automation_type": "<main use case, 5 words max>"}}\
"""


def _score_lead(client: anthropic.Anthropic, lead: dict) -> dict:
    """Call Claude to score a single lead. Returns score fields."""
    prompt = SCORE_PROMPT.format(
        name=lead.get("business_name", ""),
        industry=lead.get("industry", ""),
        city=lead.get("city", ""),
        rating=lead.get("rating", "N/A"),
        review_count=lead.get("review_count", "0"),
    )

    try:
        message = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}]
        )
        raw = message.content[0].text.strip()

        # Extract JSON even if model adds surrounding text
        start = raw.find("{")
        end   = raw.rfind("}") + 1
        if start >= 0 and end > start:
            raw = raw[start:end]

        data = json.loads(raw)
        return {
            "ai_score":       int(data.get("score", 0)),
            "score_reason":   data.get("reason", ""),
            "automation_type": data.get("automation_type", ""),
        }

    except (json.JSONDecodeError, Exception) as e:
        return {"ai_score": 0, "score_reason": f"error: {e}", "automation_type": ""}


def _load_raw_leads() -> list:
    if not os.path.exists(LEADS_RAW):
        print(f"✗ {LEADS_RAW} not found. Run scraper first.")
        return []
    with open(LEADS_RAW, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _load_already_scored() -> set:
    if not os.path.exists(LEADS_SCORED):
        return set()
    with open(LEADS_SCORED, newline="", encoding="utf-8") as f:
        return {row["place_id"] for row in csv.DictReader(f) if row.get("place_id")}


def _append_scored(leads: list):
    file_exists = os.path.exists(LEADS_SCORED)
    with open(LEADS_SCORED, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=SCORED_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(leads)


def run_scorer():
    """Score all unscored leads. Saves results with ai_score, reason, automation_type."""
    if not ANTHROPIC_API_KEY:
        print("✗ ANTHROPIC_API_KEY not set.")
        return 0

    raw_leads     = _load_raw_leads()
    already_scored = _load_already_scored()
    to_score      = [l for l in raw_leads if l.get("place_id") not in already_scored]

    if not to_score:
        print("  No new leads to score.")
        return 0

    client     = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    total      = len(to_score)
    qualified  = 0

    print(f"\n  Scoring {total} leads with Claude...\n")

    for i in range(0, total, SCORE_BATCH_SIZE):
        batch = to_score[i : i + SCORE_BATCH_SIZE]
        scored_batch = []

        for j, lead in enumerate(batch):
            global_idx = i + j + 1
            score_data = _score_lead(client, lead)
            scored_lead = {**lead, **score_data}
            scored_batch.append(scored_lead)

            score = score_data["ai_score"]
            flag  = "✓" if score >= MIN_AI_SCORE else "·"
            print(
                f"  [{global_idx:04d}/{total}] {flag} "
                f"{lead.get('business_name','?')[:35]:<35} "
                f"Score: {score}/10  {score_data.get('automation_type','')}"
            )
            if score >= MIN_AI_SCORE:
                qualified += 1

        _append_scored(scored_batch)

        if i + SCORE_BATCH_SIZE < total:
            time.sleep(SCORE_BATCH_DELAY)

    print(f"\n  Scoring complete.")
    print(f"  Total scored:    {total}")
    print(f"  Qualified (≥{MIN_AI_SCORE}): {qualified}")
    print(f"  Saved to: {LEADS_SCORED}")
    return qualified


if __name__ == "__main__":
    run_scorer()
