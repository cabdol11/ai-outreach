#!/usr/bin/env python3
"""
Contact Enricher
Finds missing emails and phone numbers for every lead in leads_output.csv.

Methods (in priority order):
  1. Hunter.io Domain Search  — finds emails registered to a business domain
  2. Website deep-scrape      — homepage, /contact, /about, /team, /staff
  3. Google Places phone      — re-queries Places API for missing phone numbers
  4. Whitepages lookup        — public phone number search (requests + BS4)

Output: data/leads_enriched.csv  (all leads with best contact info found)
"""

# ─── 0. Auto-install ─────────────────────────────────────────────────────────
import subprocess, sys, importlib

for imp, pkg in {"requests": "requests", "bs4": "beautifulsoup4", "lxml": "lxml", "dotenv": "python-dotenv"}.items():
    if importlib.util.find_spec(imp) is None:
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"])

# ─── 1. Imports ───────────────────────────────────────────────────────────────
import csv, os, re, random, time, json
from datetime import datetime
from urllib.parse import quote_plus, urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

# ─── 2. Config ────────────────────────────────────────────────────────────────
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
HUNTER_API_KEY = os.getenv("HUNTER_API_KEY", "")   # hunter.io — free tier: 25 searches/mo

DATA_DIR        = os.path.join(os.path.dirname(__file__), "data")
LEADS_INPUT     = os.path.join(DATA_DIR, "leads_output.csv")
LEADS_ENRICHED  = os.path.join(DATA_DIR, "leads_enriched.csv")
PROGRESS_FILE   = os.path.join(DATA_DIR, ".enrich_progress.json")

os.makedirs(DATA_DIR, exist_ok=True)

OUTPUT_COLUMNS = [
    "business_name", "category", "phone", "email", "website",
    "address", "city", "state", "source", "has_website",
    "review_count", "email_found", "email_source", "phone_source",
    "social_media", "scraped_at", "enriched_at",
]

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.I)
PHONE_RE = re.compile(r"""
    (?:(?:\+1[\s\-.]?))?                    # optional +1
    (?:\(?\d{3}\)?[\s\-.]?)                 # area code
    \d{3}[\s\-.]?\d{4}                      # number
""", re.VERBOSE)

EXCLUDED_EMAIL_DOMAINS = {
    "example.com", "domain.com", "email.com", "test.com", "yoursite.com",
    "sentry.io", "w3.org", "schema.org", "google.com", "apple.com",
    "microsoft.com", "wixpress.com", "squarespace.com", "amazonaws.com",
    "cloudflare.com", "wordpress.com", "godaddy.com", "hostgator.com",
}

# Pages to try per website (in order)
CONTACT_PATHS = [
    "", "/contact", "/contact-us", "/contactus",
    "/about", "/about-us", "/aboutus",
    "/team", "/our-team", "/staff", "/meet-the-team",
    "/reach-us", "/reach-out", "/get-in-touch",
    "/locations", "/location", "/find-us",
]


# ─── 3. Utilities ─────────────────────────────────────────────────────────────

def _headers():
    return {
        "User-Agent":      random.choice(USER_AGENTS),
        "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Connection":      "keep-alive",
    }

def _get(url: str, timeout: int = 12) -> requests.Response | None:
    time.sleep(random.uniform(0.8, 1.8))
    try:
        r = requests.get(url, headers=_headers(), timeout=timeout, allow_redirects=True)
        r.raise_for_status()
        return r
    except Exception:
        return None

def _normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return raw.strip()

def _clean_email(e: str) -> str:
    e = e.lower().strip(".,;:)(")
    domain = e.split("@")[-1] if "@" in e else ""
    if domain in EXCLUDED_EMAIL_DOMAINS:
        return ""
    if any(x in domain for x in [".png", ".jpg", ".gif", ".svg", ".woff", ".css", ".js", ".php?"]):
        return ""
    if len(e) < 6 or len(e) > 80:
        return ""
    if not re.match(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$", e):
        return ""
    return e

def _extract_phones_from_html(html: str) -> list:
    raw = PHONE_RE.findall(html)
    seen, clean = set(), []
    for r in raw:
        n = _normalize_phone(r)
        digits = re.sub(r"\D", "", n)
        if len(digits) >= 10 and digits not in seen:
            seen.add(digits)
            clean.append(n)
    return clean[:3]

def _extract_emails_from_html(html: str) -> list:
    found = EMAIL_RE.findall(html)
    seen, clean = set(), []
    for e in found:
        c = _clean_email(e)
        if c and c not in seen:
            seen.add(c)
            clean.append(c)
    return clean[:5]

def _domain_from_url(url: str) -> str:
    try:
        p = urlparse(url if url.startswith("http") else "https://" + url)
        host = p.netloc or p.path
        return host.replace("www.", "").split("/")[0].lower()
    except Exception:
        return ""


# ─── 4. Method 1: Hunter.io Domain Search ────────────────────────────────────

_HUNTER_URL = "https://api.hunter.io/v2/domain-search"

def hunter_find_email(domain: str) -> tuple[str, str]:
    """
    Search Hunter.io for emails on a domain.
    Returns (email, confidence_score_str).
    Free tier: 25 searches/month. Get key at hunter.io.
    """
    if not HUNTER_API_KEY or not domain:
        return "", ""
    try:
        r = requests.get(_HUNTER_URL, params={
            "domain":  domain,
            "api_key": HUNTER_API_KEY,
            "limit":   5,
        }, timeout=10)
        data = r.json()

        if data.get("errors"):
            return "", ""

        emails_found = data.get("data", {}).get("emails", [])
        if not emails_found:
            # Try generic email pattern from Hunter's pattern field
            pattern     = data.get("data", {}).get("pattern", "")
            first_name  = "info"
            if pattern and domain:
                guessed = f"info@{domain}"
                return guessed, "guessed"
            return "", ""

        # Sort by confidence (highest first), prefer non-personal emails
        emails_found.sort(key=lambda x: (-x.get("confidence", 0)))
        best = emails_found[0]
        return best.get("value", ""), str(best.get("confidence", ""))

    except Exception:
        return "", ""


# ─── 5. Method 2: Deep website scrape ────────────────────────────────────────

def website_deep_scrape(url: str) -> tuple[str, str]:
    """
    Crawl up to 6 pages on a business website.
    Returns (email, phone).
    Prioritizes: mailto: links > regex email > phone links > regex phone.
    """
    if not url or not url.startswith("http"):
        return "", ""

    base    = url.rstrip("/")
    found_email, found_phone = "", ""

    for path in CONTACT_PATHS[:6]:
        page_url = base + path if path else base
        r = _get(page_url, timeout=10)
        if not r:
            continue

        soup = BeautifulSoup(r.text, "lxml")

        # --- Email ---
        if not found_email:
            # 1. Explicit mailto: link (highest confidence)
            for a in soup.find_all("a", href=True):
                h = a["href"].lower()
                if h.startswith("mailto:"):
                    email = h[7:].split("?")[0].strip()
                    c = _clean_email(email)
                    if c:
                        found_email = c
                        break

            # 2. Regex over full HTML (skip if path is just homepage — too noisy)
            if not found_email and path in ["/contact", "/contact-us", "/about", "/about-us"]:
                emails = _extract_emails_from_html(r.text)
                if emails:
                    found_email = emails[0]

        # --- Phone ---
        if not found_phone:
            # 1. tel: link (highest confidence)
            for a in soup.find_all("a", href=True):
                h = a["href"]
                if h.startswith("tel:"):
                    phone_raw = h[4:].strip()
                    n = _normalize_phone(phone_raw)
                    if len(re.sub(r"\D", "", n)) >= 10:
                        found_phone = n
                        break

            # 2. Regex fallback
            if not found_phone:
                phones = _extract_phones_from_html(r.text)
                if phones:
                    found_phone = phones[0]

        if found_email and found_phone:
            break

        time.sleep(0.3)

    return found_email, found_phone


# ─── 6. Method 3: Google Places phone lookup ─────────────────────────────────

_GP_TEXT   = "https://maps.googleapis.com/maps/api/place/textsearch/json"
_GP_DETAIL = "https://maps.googleapis.com/maps/api/place/details/json"

def google_find_phone(business_name: str, city: str, state: str) -> str:
    if not GOOGLE_API_KEY:
        return ""
    try:
        r = requests.get(_GP_TEXT, params={
            "query": f"{business_name} in {city}, {state}",
            "key":   GOOGLE_API_KEY,
        }, timeout=10)
        results = r.json().get("results", [])
        if not results:
            return ""

        place_id = results[0].get("place_id", "")
        if not place_id:
            return ""

        r2 = requests.get(_GP_DETAIL, params={
            "place_id": place_id,
            "fields":   "formatted_phone_number",
            "key":      GOOGLE_API_KEY,
        }, timeout=10)
        return r2.json().get("result", {}).get("formatted_phone_number", "")
    except Exception:
        return ""


# ─── 7. Method 4: Whitepages phone lookup ────────────────────────────────────

def whitepages_find_phone(business_name: str, city: str, state: str) -> str:
    """Scrape Whitepages business search for phone number."""
    query = f"{business_name} {city} {state}"
    url   = f"https://www.whitepages.com/business/search?utf8=%E2%9C%93&key={quote_plus(query)}"
    r     = _get(url, timeout=12)
    if not r:
        return ""

    soup = BeautifulSoup(r.text, "lxml")

    # Try first result
    result = soup.select_one("li.business-card, div[class*='result-card'], div.listing")
    if not result:
        # Fallback: regex on full page
        phones = _extract_phones_from_html(r.text)
        return phones[0] if phones else ""

    phone_tag = result.select_one("a[href^='tel:'], span[class*='phone'], .phone")
    if phone_tag:
        h = phone_tag.get("href", "")
        if h.startswith("tel:"):
            return _normalize_phone(h[4:])
        return _normalize_phone(phone_tag.get_text(strip=True))

    phones = _extract_phones_from_html(result.get_text())
    return phones[0] if phones else ""


# ─── 8. Progress tracking ─────────────────────────────────────────────────────

def _load_progress() -> set:
    if not os.path.exists(PROGRESS_FILE):
        return set()
    try:
        with open(PROGRESS_FILE) as f:
            return set(json.load(f))
    except Exception:
        return set()

def _save_progress(done_ids: set):
    with open(PROGRESS_FILE, "w") as f:
        json.dump(list(done_ids), f)


# ─── 9. Main enricher ─────────────────────────────────────────────────────────

def run_enricher(
    input_csv: str  = LEADS_INPUT,
    output_csv: str = LEADS_ENRICHED,
    resume: bool    = True,
):
    """
    Enrich all leads with emails and phone numbers.
    resume=True skips leads already enriched (safe to restart).
    """
    if not os.path.exists(input_csv):
        print(f"✗ Input file not found: {input_csv}")
        print(f"  Run scrape_local.py first.")
        return

    with open(input_csv, newline="", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))

    done_ids = _load_progress() if resume else set()
    total    = len(leads)

    print(f"\n  Contact Enricher — {total} leads")
    print(f"  Hunter.io: {'✓ enabled' if HUNTER_API_KEY else '✗ not configured (add HUNTER_API_KEY to .env)'}")
    print(f"  Google:    {'✓ enabled' if GOOGLE_API_KEY else '✗ not configured'}")
    print(f"  Resume:    {len(done_ids)} already done, {total - len(done_ids)} remaining\n")

    # Load already-enriched leads if resuming
    enriched_map = {}
    if resume and os.path.exists(output_csv):
        with open(output_csv, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key = _lead_key(row)
                enriched_map[key] = row

    results = []

    for i, lead in enumerate(leads, 1):
        key  = _lead_key(lead)
        name = lead.get("business_name", "?")[:38]

        # Skip if already enriched
        if key in done_ids and key in enriched_map:
            results.append(enriched_map[key])
            continue

        website     = lead.get("website", "").strip()
        domain      = _domain_from_url(website)
        has_website = lead.get("has_website", "no") == "yes"

        current_email = lead.get("email", "").strip()
        current_phone = lead.get("phone", "").strip()

        best_email, email_src = current_email, "scraper" if current_email else ""
        best_phone, phone_src = current_phone, "scraper" if current_phone else ""

        print(f"  [{i:04d}/{total}] {name:<38}", end=" ", flush=True)

        # ── Email enrichment ──────────────────────────────────────────────────
        if not best_email:
            # 1. Hunter.io
            if HUNTER_API_KEY and domain:
                h_email, h_conf = hunter_find_email(domain)
                if h_email:
                    best_email = h_email
                    email_src  = f"hunter.io ({h_conf}%)"

            # 2. Deep website scrape
            if not best_email and has_website:
                w_email, w_phone = website_deep_scrape(website)
                if w_email:
                    best_email = w_email
                    email_src  = "website"
                if w_phone and not best_phone:
                    best_phone = w_phone
                    phone_src  = "website"

        # ── Phone enrichment ─────────────────────────────────────────────────
        if not best_phone:
            # 3. Google Places
            if GOOGLE_API_KEY:
                gp = google_find_phone(
                    lead.get("business_name", ""),
                    lead.get("city", ""),
                    lead.get("state", ""),
                )
                if gp:
                    best_phone = gp
                    phone_src  = "Google Places"

            # 4. Whitepages
            if not best_phone:
                wp = whitepages_find_phone(
                    lead.get("business_name", ""),
                    lead.get("city", ""),
                    lead.get("state", ""),
                )
                if wp:
                    best_phone = wp
                    phone_src  = "Whitepages"

        # ── Log result ────────────────────────────────────────────────────────
        e_flag = f"✓ {best_email[:28]}" if best_email else "· no email"
        p_flag = f"✓ {best_phone}"      if best_phone else "· no phone"
        print(f" E:{e_flag:<32} P:{p_flag}")

        # Build enriched row
        enriched = dict(lead)
        enriched.update({
            "email":        best_email,
            "phone":        best_phone,
            "email_found":  "yes" if best_email else "no",
            "email_source": email_src,
            "phone_source": phone_src,
            "enriched_at":  datetime.now().isoformat(),
        })
        # Ensure all columns exist
        for col in OUTPUT_COLUMNS:
            enriched.setdefault(col, "")

        results.append(enriched)
        enriched_map[key] = enriched
        done_ids.add(key)

        # Save progress every 25 leads
        if i % 25 == 0:
            _flush_results(results, output_csv)
            _save_progress(done_ids)

    # Final save
    _flush_results(results, output_csv)
    _save_progress(done_ids)
    _print_summary(results)

    # Clean up progress file on completion
    if os.path.exists(PROGRESS_FILE):
        os.remove(PROGRESS_FILE)

    return results


def _lead_key(lead: dict) -> str:
    phone  = re.sub(r"\D", "", lead.get("phone", ""))[-10:]
    name   = re.sub(r"\W", "", lead.get("business_name", "")).lower()[:20]
    city   = lead.get("city", "").lower()[:10]
    return phone if len(phone) == 10 else f"{name}_{city}"


def _flush_results(results: list, path: str):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)


def _print_summary(results: list):
    total      = len(results)
    with_email = sum(1 for r in results if r.get("email_found") == "yes" or r.get("email"))
    with_phone = sum(1 for r in results if r.get("phone"))
    both       = sum(1 for r in results if (r.get("email") or r.get("email_found") == "yes") and r.get("phone"))

    by_email_src = {}
    for r in results:
        src = r.get("email_source", "") or "not found"
        by_email_src[src] = by_email_src.get(src, 0) + 1

    w = 55
    print("\n" + "═" * w)
    print("  ENRICHMENT COMPLETE".center(w))
    print("═" * w)
    print(f"\n  Total leads:        {total:>6,}")
    print(f"  With email:         {with_email:>6,}  ({with_email/total*100:.0f}%)" if total else "")
    print(f"  With phone:         {with_phone:>6,}  ({with_phone/total*100:.0f}%)" if total else "")
    print(f"  With both:          {both:>6,}  ({both/total*100:.0f}%)"             if total else "")

    print(f"\n  EMAIL SOURCES")
    for src, cnt in sorted(by_email_src.items(), key=lambda x: -x[1]):
        print(f"  {src:<30} {cnt:>5}")

    print(f"\n  OUTPUT: {LEADS_ENRICHED}")
    print("═" * w + "\n")


# ─── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Contact Enricher — fills in missing emails + phones")
    parser.add_argument("--input",   default=LEADS_INPUT,    help=f"Input CSV (default: {LEADS_INPUT})")
    parser.add_argument("--output",  default=LEADS_ENRICHED, help=f"Output CSV (default: {LEADS_ENRICHED})")
    parser.add_argument("--no-resume", action="store_true",  help="Re-enrich all leads from scratch")
    args = parser.parse_args()

    run_enricher(
        input_csv  = args.input,
        output_csv = args.output,
        resume     = not args.no_resume,
    )
