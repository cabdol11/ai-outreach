"""
AI Outreach System — Configuration
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ─── API Keys ─────────────────────────────────────────────────────────────
GOOGLE_API_KEY    = os.getenv("GOOGLE_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
SENDGRID_API_KEY  = os.getenv("SENDGRID_API_KEY", "")
FROM_EMAIL        = os.getenv("FROM_EMAIL", "")
FROM_NAME         = os.getenv("FROM_NAME", "AI Automation Co")
REPLY_TO          = os.getenv("REPLY_TO", "")
YOUR_ADDRESS      = os.getenv("YOUR_ADDRESS", "123 Main St, Nashville, TN 37201")

# ─── Pipeline settings ────────────────────────────────────────────────────
MIN_AI_SCORE      = 6       # Only email leads scored >= this
MAX_EMAILS_PER_DAY = 80     # Stay under SendGrid free tier
SEND_DELAY_MIN    = 30      # Seconds between sends (min)
SEND_DELAY_MAX    = 60      # Seconds between sends (max)
SCORE_BATCH_SIZE  = 10      # Leads per scoring batch
SCORE_BATCH_DELAY = 1.0     # Seconds between scoring batches
SCRAPE_DELAY      = 0.5     # Seconds between Google API calls
SCRAPE_RETRIES    = 3       # Retry attempts on API error

# ─── Data files ───────────────────────────────────────────────────────────
DATA_DIR          = "data"
LEADS_RAW         = f"{DATA_DIR}/leads_raw.csv"
LEADS_SCORED      = f"{DATA_DIR}/leads_scored.csv"
OUTREACH_LOG      = f"{DATA_DIR}/outreach_log.csv"

# ─── Tennessee cities ─────────────────────────────────────────────────────
TN_CITIES = [
    "Nashville, TN",
    "Memphis, TN",
    "Knoxville, TN",
    "Chattanooga, TN",
    "Clarksville, TN",
    "Murfreesboro, TN",
    "Franklin, TN",
    "Jackson, TN",
    "Johnson City, TN",
    "Bartlett, TN",
    "Hendersonville, TN",
    "Kingsport, TN",
    "Collierville, TN",
    "Smyrna, TN",
    "Cleveland, TN",
    "Brentwood, TN",
    "Germantown, TN",
    "Columbia, TN",
    "Spring Hill, TN",
    "La Vergne, TN",
]

# ─── Industries → Google Places search terms ──────────────────────────────
INDUSTRIES = {
    "HVAC": [
        "hvac contractor",
        "air conditioning contractor",
        "heating contractor",
    ],
    "Plumbing": [
        "plumber",
        "plumbing contractor",
    ],
    "Electrical": [
        "electrician",
        "electrical contractor",
    ],
    "Roofing": [
        "roofing contractor",
        "roofer",
    ],
    "Landscaping": [
        "landscaping company",
        "lawn care service",
    ],
    "Restaurant": [
        "restaurant",
        "diner",
        "cafe",
        "food truck",
    ],
    "Retail": [
        "retail store",
        "boutique",
        "shop",
    ],
    "Medical": [
        "medical office",
        "dentist",
        "chiropractor",
        "physical therapy",
    ],
    "Legal": [
        "law firm",
        "attorney",
        "lawyer",
    ],
    "Automotive": [
        "auto repair",
        "car dealership",
        "auto body shop",
    ],
    "Cleaning": [
        "cleaning service",
        "janitorial service",
        "maid service",
    ],
    "Pest Control": [
        "pest control",
        "exterminator",
    ],
    "Real Estate": [
        "real estate agency",
        "property management",
    ],
    "Salon/Spa": [
        "hair salon",
        "nail salon",
        "day spa",
        "barber shop",
    ],
    "Fitness": [
        "gym",
        "personal trainer",
        "yoga studio",
        "CrossFit",
    ],
}
