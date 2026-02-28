# AI Outreach System

AI-powered B2B lead generation and cold email pipeline targeting Tennessee businesses.

**Pipeline:** Google Places → Claude AI scoring → Claude AI email writing → SendGrid delivery

---

## Setup

```bash
cd ~/ai-outreach
pip install -r requirements.txt
cp .env.template .env
# Fill in your keys in .env
```

### Required API Keys (in `.env`)

| Key | Source |
|-----|--------|
| `GOOGLE_API_KEY` | console.cloud.google.com → Places API |
| `ANTHROPIC_API_KEY` | console.anthropic.com |
| `SENDGRID_API_KEY` | app.sendgrid.com → Settings → API Keys |
| `FROM_EMAIL` | Verified sender in SendGrid |
| `FROM_NAME` | Your company name |
| `REPLY_TO` | Your reply-to email |
| `YOUR_ADDRESS` | Physical address (CAN-SPAM required) |

---

## Run

```bash
# Full pipeline (all 4 phases)
python main.py --all

# Individual phases
python main.py --scrape      # Phase 1: Pull leads from Google Places
python main.py --score       # Phase 2: Score with Claude AI (saves ≥6 only)
python main.py --generate    # Phase 3: Write personalized emails with Claude AI
python main.py --send        # Phase 4: Send via SendGrid (80/day limit)

# Safe testing
python main.py --send --dry-run              # Preview without sending
python main.py --send --to you@gmail.com     # Send all to yourself first

# Check status
python main.py --status      # Pipeline counts at each stage
python main.py --dashboard   # Full reply/conversion analytics
```

---

## Track Replies

When a lead replies, log it manually:

```bash
python tracker.py log-reply PLACE_ID "Business Name" --type booked --notes "Call Thu 2pm"
python tracker.py dashboard
python tracker.py replies
```

Reply types: `interested` | `not_interested` | `unsubscribe` | `booked` | `closed`

---

## Data Files

```
data/
  leads_raw.csv       # All scraped leads (Google Places)
  leads_scored.csv    # Leads scored ≥6 by Claude AI
  outreach_log.csv    # Generated emails (subject + body)
  send_log.csv        # Every send attempt with status
  reply_log.csv       # Manually logged replies
```

---

## Config (`config.py`)

| Setting | Default | Description |
|---------|---------|-------------|
| `MIN_AI_SCORE` | 6 | Minimum score to qualify for outreach |
| `MAX_EMAILS_PER_DAY` | 80 | SendGrid free tier daily limit |
| `SEND_DELAY_MIN/MAX` | 30–60s | Random delay between sends |
| `SCORE_BATCH_SIZE` | 10 | Leads per Claude scoring batch |
| `TN_CITIES` | 20 cities | Tennessee target markets |
| `INDUSTRIES` | 15 industries | HVAC, Medical, Restaurant, etc. |

---

## Architecture

```
main.py          # Orchestrator — runs all phases
scraper.py       # Google Places Text Search + Place Details API
scorer.py        # Claude Haiku — scores 1-10, returns JSON
email_gen.py     # Claude Haiku — writes personalized cold email
sender.py        # SendGrid — rate-limited bulk send, CAN-SPAM footer
tracker.py       # CSV-based pipeline analytics + reply logging
config.py        # All settings, API keys, cities, industries
```
