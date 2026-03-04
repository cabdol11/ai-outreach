#!/usr/bin/env python3
"""
Local Business Lead Scraper
Target : Businesses within 50 miles of Bartlett, TN 38135
Sources: Google Places API · Yellow Pages · BBB · Yelp · Chamber directories
Output : data/leads_output.csv   — all leads
         data/leads_priority.csv — no website OR <10 reviews OR no email
"""

# ─── 0. Auto-install dependencies ────────────────────────────────────────────
import subprocess, sys, importlib

_PACKAGES = {
    "requests":       "requests",
    "bs4":            "beautifulsoup4",
    "lxml":           "lxml",
    "dotenv":         "python-dotenv",
}

def _ensure_deps():
    missing = [pkg for imp, pkg in _PACKAGES.items()
               if importlib.util.find_spec(imp) is None]
    if missing:
        print(f"  Installing: {', '.join(missing)} ...")
        subprocess.check_call([sys.executable, "-m", "pip", "install"] + missing + ["-q"])
    # Playwright
    if importlib.util.find_spec("playwright") is None:
        print("  Installing playwright ...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "playwright", "-q"])
        try:
            subprocess.check_call(
                [sys.executable, "-m", "playwright", "install", "chromium", "--with-deps"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except Exception:
            pass

_ensure_deps()

# ─── 1. Imports ───────────────────────────────────────────────────────────────
import csv, json, os, re, random, time
from datetime import datetime
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

# Playwright (optional — graceful skip if not installed)
try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_OK = True
except ImportError:
    PLAYWRIGHT_OK = False

# ─── 2. Configuration ─────────────────────────────────────────────────────────
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
OUTPUT_DIR     = os.path.join(os.path.dirname(__file__), "data")
LEADS_OUTPUT   = os.path.join(OUTPUT_DIR, "leads_output.csv")
LEADS_PRIORITY = os.path.join(OUTPUT_DIR, "leads_priority.csv")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Cities within ~50 miles of Bartlett, TN 38135
TARGET_CITIES = [
    ("Bartlett",      "TN"),
    ("Memphis",       "TN"),
    ("Germantown",    "TN"),
    ("Collierville",  "TN"),
    ("Arlington",     "TN"),
    ("Lakeland",      "TN"),
    ("Millington",    "TN"),
    ("Munford",       "TN"),
    ("Covington",     "TN"),
    ("Atoka",         "TN"),
    ("Southaven",     "MS"),
    ("Olive Branch",  "MS"),
    ("Horn Lake",     "MS"),
    ("Hernando",      "MS"),
    ("Marion",        "AR"),
    ("West Memphis",  "AR"),
    ("Jackson",       "TN"),
    ("Dyersburg",     "TN"),
]

CATEGORIES = {
    "HVAC":         ["hvac contractor", "air conditioning repair", "heating contractor"],
    "Plumbing":     ["plumber", "plumbing service"],
    "Auto Repair":  ["auto repair shop", "mechanic", "auto body shop"],
    "Restaurant":   ["restaurant", "diner", "cafe"],
    "Landscaping":  ["landscaping company", "lawn care service"],
    "Electrical":   ["electrician", "electrical contractor"],
    "Roofing":      ["roofing contractor", "roofer"],
    "Pest Control": ["pest control", "exterminator"],
    "Cleaning":     ["cleaning service", "maid service", "janitorial"],
    "Medical":      ["chiropractor", "dentist", "medical office"],
    "Legal":        ["law firm", "attorney"],
    "Real Estate":  ["real estate agency", "property management"],
    "Fitness":      ["gym", "fitness studio", "yoga studio"],
    "Salon":        ["hair salon", "barbershop", "nail salon"],
    "Veterinary":   ["veterinarian", "animal hospital"],
}

OUTPUT_COLUMNS = [
    "business_name", "category", "phone", "email", "website",
    "address", "city", "state", "source", "has_website",
    "review_count", "email_found", "social_media", "scraped_at",
]

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.I)

EXCLUDED_EMAIL_DOMAINS = {
    "example.com", "domain.com", "email.com", "test.com", "yoursite.com",
    "sentry.io", "w3.org", "schema.org", "google.com", "apple.com",
    "microsoft.com", "wixpress.com", "squarespace.com", "wordpress.com",
    "amazonaws.com", "cloudflare.com",
}

SOCIAL_PATTERNS = {
    "Facebook":  r"facebook\.com/(?!sharer|share|dialog|plugins)",
    "Instagram": r"instagram\.com/",
    "Twitter":   r"twitter\.com/|x\.com/(?!share|intent)",
    "LinkedIn":  r"linkedin\.com/",
    "TikTok":    r"tiktok\.com/",
    "YouTube":   r"youtube\.com/(?!watch|embed|yt/)",
}


# ─── 3. Core utilities ────────────────────────────────────────────────────────

def _headers():
    return {
        "User-Agent":      random.choice(USER_AGENTS),
        "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection":      "keep-alive",
        "DNT":             "1",
    }

def _get(url: str, timeout: int = 12) -> requests.Response | None:
    time.sleep(random.uniform(1.0, 2.2))
    try:
        r = requests.get(url, headers=_headers(), timeout=timeout, allow_redirects=True)
        r.raise_for_status()
        return r
    except Exception:
        return None

def _slug(city: str, state: str) -> str:
    return f"{city}, {state}"

def _make_lead(
    name="", category="", phone="", email="", website="",
    address="", city="", state="", source="",
    review_count="", social_media="",
) -> dict:
    has_web = "yes" if website and website.startswith("http") else "no"
    return {
        "business_name": name.strip(),
        "category":      category,
        "phone":         phone.strip(),
        "email":         email.strip().lower(),
        "website":       website.strip(),
        "address":       address.strip(),
        "city":          city.strip(),
        "state":         state.strip(),
        "source":        source,
        "has_website":   has_web,
        "review_count":  str(review_count).strip(),
        "email_found":   "pending",
        "social_media":  social_media,
        "scraped_at":    datetime.now().isoformat(),
    }


# ─── 4. Email extractor ───────────────────────────────────────────────────────

def _clean_emails(raw: list) -> list:
    seen, result = set(), []
    for e in raw:
        e = e.lower().strip(".,;:)")
        domain = e.split("@")[-1] if "@" in e else ""
        if domain in EXCLUDED_EMAIL_DOMAINS:
            continue
        if any(x in domain for x in [".png", ".jpg", ".gif", ".svg", ".woff", ".css", ".js"]):
            continue
        if len(e) > 80 or len(e) < 6:
            continue
        if e not in seen:
            seen.add(e)
            result.append(e)
    return result

def extract_email_from_website(url: str) -> str:
    """Visit up to 3 pages on a business site, return best email or ''."""
    if not url or not url.startswith("http"):
        return ""

    base  = url.rstrip("/")
    pages = [url, base + "/contact", base + "/contact-us"]

    for page_url in pages:
        r = _get(page_url, timeout=10)
        if not r:
            continue

        soup = BeautifulSoup(r.text, "lxml")

        # Highest confidence: explicit mailto: link
        for a in soup.find_all("a", href=True):
            h = a["href"]
            if h.lower().startswith("mailto:"):
                email = h[7:].split("?")[0].strip().lower()
                cleaned = _clean_emails([email])
                if cleaned:
                    return cleaned[0]

        # Fallback: regex over full HTML
        emails = _clean_emails(EMAIL_RE.findall(r.text))
        if emails:
            return emails[0]

        time.sleep(0.3)

    return ""

def extract_social(html: str) -> str:
    found = []
    for platform, pat in SOCIAL_PATTERNS.items():
        if re.search(pat, html, re.I):
            found.append(platform)
    return ", ".join(found)


# ─── 5. Source: Google Places API ────────────────────────────────────────────

_GP_TEXT   = "https://maps.googleapis.com/maps/api/place/textsearch/json"
_GP_DETAIL = "https://maps.googleapis.com/maps/api/place/details/json"

def _gp_detail(place_id: str) -> dict:
    try:
        r = requests.get(_GP_DETAIL, params={
            "place_id": place_id,
            "fields":   "formatted_phone_number,website",
            "key":      GOOGLE_API_KEY,
        }, timeout=10)
        res = r.json().get("result", {})
        return {"phone": res.get("formatted_phone_number", ""), "website": res.get("website", "")}
    except Exception:
        return {"phone": "", "website": ""}

def scrape_google_places(category: str, term: str, city: str, state: str) -> list:
    if not GOOGLE_API_KEY:
        return []
    leads = []
    try:
        r = requests.get(_GP_TEXT, params={
            "query": f"{term} in {city}, {state}",
            "key":   GOOGLE_API_KEY,
        }, timeout=12)
        data = r.json()
        if data.get("status") not in ("OK", "ZERO_RESULTS"):
            return []
        for place in data.get("results", []):
            d = _gp_detail(place.get("place_id", ""))
            leads.append(_make_lead(
                name         = place.get("name", ""),
                category     = category,
                phone        = d["phone"],
                website      = d["website"],
                address      = place.get("formatted_address", ""),
                city         = city,
                state        = state,
                source       = "Google Places",
                review_count = place.get("user_ratings_total", ""),
            ))
            time.sleep(0.25)
    except Exception as e:
        print(f"    ✗ Google Places error ({city} / {term}): {e}")
    return leads


# ─── 6. Source: Yellow Pages ──────────────────────────────────────────────────

_YP_BASE = "https://www.yellowpages.com/search"

def scrape_yellow_pages(category: str, term: str, city: str, state: str) -> list:
    geo   = f"{city}, {state}"
    url   = f"{_YP_BASE}?search_terms={quote_plus(term)}&geo_location_terms={quote_plus(geo)}"
    leads = []

    r = _get(url)
    if not r:
        return []

    soup = BeautifulSoup(r.text, "lxml")

    for card in soup.select("div.result div.v-card, div.result"):
        # Business name
        name_tag = card.select_one("a.business-name, h2.n a")
        if not name_tag:
            continue
        name = name_tag.get_text(strip=True)

        # Phone
        phone_tag = card.select_one(".phones.phone.primary, .phones")
        phone = phone_tag.get_text(strip=True) if phone_tag else ""

        # Address
        street_tag   = card.select_one(".street-address")
        locality_tag = card.select_one(".locality")
        address = " ".join(filter(None, [
            street_tag.get_text(strip=True)   if street_tag   else "",
            locality_tag.get_text(strip=True) if locality_tag else "",
        ]))

        # Website
        web_tag = card.select_one("a.track-visit-website, a[href*='yellowpages.com/url']")
        website = ""
        if web_tag:
            href = web_tag.get("href", "")
            # YP sometimes wraps the URL
            if "yellowpages.com/url" in href:
                m = re.search(r"url=([^&]+)", href)
                website = m.group(1) if m else ""
            elif href.startswith("http"):
                website = href

        if not name:
            continue

        leads.append(_make_lead(
            name    = name,
            category= category,
            phone   = phone,
            website = website,
            address = address,
            city    = city,
            state   = state,
            source  = "Yellow Pages",
        ))

    return leads


# ─── 7. Source: BBB ───────────────────────────────────────────────────────────

_BBB_URL = "https://www.bbb.org/search"

def scrape_bbb(category: str, term: str, city: str, state: str) -> list:
    """Scrape BBB.org — uses Playwright if available, otherwise requests."""
    if not PLAYWRIGHT_OK:
        return _scrape_bbb_requests(category, term, city, state)
    return _scrape_bbb_playwright(category, term, city, state)

def _scrape_bbb_requests(category, term, city, state):
    geo  = f"{city}, {state}"
    url  = f"{_BBB_URL}?find_text={quote_plus(term)}&find_loc={quote_plus(geo)}"
    r    = _get(url)
    if not r:
        return []

    leads = []
    soup  = BeautifulSoup(r.text, "lxml")

    for card in soup.select("[class*='SearchResult_resultItem'], [data-testid*='result']"):
        name_tag = card.select_one("a[data-cy='biz-name'], h3 a, .business-name")
        if not name_tag:
            continue
        phone_tag = card.select_one("[data-cy='phone'], .phone")
        addr_tag  = card.select_one("[class*='Address'], .address")

        leads.append(_make_lead(
            name    = name_tag.get_text(strip=True),
            category= category,
            phone   = phone_tag.get_text(strip=True) if phone_tag else "",
            address = addr_tag.get_text(strip=True)  if addr_tag  else "",
            city    = city,
            state   = state,
            source  = "BBB",
        ))
    return leads

def _scrape_bbb_playwright(category, term, city, state):
    geo   = f"{city}, {state}"
    url   = f"{_BBB_URL}?find_text={quote_plus(term)}&find_loc={quote_plus(geo)}"
    leads = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page    = browser.new_page(user_agent=random.choice(USER_AGENTS))
            page.goto(url, timeout=20000)
            page.wait_for_timeout(3000)
            html = page.content()
            browser.close()

        soup = BeautifulSoup(html, "lxml")
        for card in soup.select("[class*='resultItem'], [data-cy='search-result']"):
            name_tag  = card.select_one("a[data-cy='biz-name'], h3 a")
            phone_tag = card.select_one("[data-cy='phone'], .phone")
            addr_tag  = card.select_one("[class*='Address'], .address")
            web_tag   = card.select_one("a[data-cy='biz-website']")

            if not name_tag:
                continue

            leads.append(_make_lead(
                name    = name_tag.get_text(strip=True),
                category= category,
                phone   = phone_tag.get_text(strip=True) if phone_tag else "",
                website = web_tag.get("href", "")         if web_tag   else "",
                address = addr_tag.get_text(strip=True)   if addr_tag  else "",
                city    = city,
                state   = state,
                source  = "BBB",
            ))
    except Exception as e:
        print(f"    ✗ BBB Playwright error: {e}")
    return leads


# ─── 8. Source: Yelp (Playwright) ────────────────────────────────────────────

_YELP_URL = "https://www.yelp.com/search"

def scrape_yelp(category: str, term: str, city: str, state: str) -> list:
    if not PLAYWRIGHT_OK:
        print(f"    ⚠ Yelp skipped (playwright not available)")
        return []

    find_loc = f"{city}, {state}"
    url      = f"{_YELP_URL}?find_desc={quote_plus(term)}&find_loc={quote_plus(find_loc)}"
    leads    = []

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page    = browser.new_page(user_agent=random.choice(USER_AGENTS))
            page.goto(url, timeout=25000)
            page.wait_for_timeout(4000)

            # Scroll to load more results
            page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
            page.wait_for_timeout(2000)

            html = page.content()
            browser.close()

        soup = BeautifulSoup(html, "lxml")

        # Yelp structures change often — try multiple selectors
        cards = (
            soup.select("li[class*='businessList__']") or
            soup.select("div[class*='arrange-unit__']") or
            soup.select("h3 a[class*='css-']")
        )

        for card in cards:
            # Name
            name_tag = card.select_one("a[class*='businessName'], h3 a, span[class*='displayName']")
            if not name_tag:
                continue
            name = name_tag.get_text(strip=True)
            if not name:
                continue

            # Phone — often not on Yelp listings page, need detail page
            phone_tag = card.select_one("p[class*='phoneNumber']")
            phone     = phone_tag.get_text(strip=True) if phone_tag else ""

            # Address
            addr_tag  = card.select_one("address, p[class*='secondaryAttributes']")
            address   = addr_tag.get_text(strip=True) if addr_tag else ""

            # Review count
            review_tag = card.select_one("span[class*='reviewCount'], span[aria-label*='review']")
            review_ct  = ""
            if review_tag:
                m = re.search(r"(\d+)", review_tag.get_text())
                review_ct = m.group(1) if m else ""

            leads.append(_make_lead(
                name         = name,
                category     = category,
                phone        = phone,
                address      = address,
                city         = city,
                state        = state,
                source       = "Yelp",
                review_count = review_ct,
            ))

    except Exception as e:
        print(f"    ✗ Yelp error ({city} / {term}): {e}")
    return leads


# ─── 9. Source: Chamber of Commerce Directories ───────────────────────────────

CHAMBERS = [
    {
        "name":    "Bartlett Area Chamber",
        "url":     "https://www.bartlettchamber.org/business-directory",
        "city":    "Bartlett",
        "state":   "TN",
    },
    {
        "name":    "Germantown Chamber",
        "url":     "https://www.germantownchamber.com/members",
        "city":    "Germantown",
        "state":   "TN",
    },
    {
        "name":    "Collierville Chamber",
        "url":     "https://www.colliervillechamber.com/members/member-directory",
        "city":    "Collierville",
        "state":   "TN",
    },
    {
        "name":    "Memphis Chamber",
        "url":     "https://www.memphischamber.com/members/find-a-member",
        "city":    "Memphis",
        "state":   "TN",
    },
]

def scrape_chamber(chamber: dict) -> list:
    r = _get(chamber["url"])
    if not r:
        return []

    leads = []
    soup  = BeautifulSoup(r.text, "lxml")

    # Generic directory scraping — tries common member-listing patterns
    for card in soup.select(
        "div.member-listing, div[class*='member'], "
        "li[class*='business'], div[class*='directory'], "
        "div.listing, article[class*='listing']"
    ):
        name_tag  = card.select_one("h2, h3, h4, .name, .business-name, strong")
        phone_tag = card.select_one("a[href^='tel:'], .phone, [class*='phone']")
        web_tag   = card.select_one("a[href^='http'][class*='web'], a[class*='website']")

        if not name_tag:
            continue

        phone = ""
        if phone_tag:
            href  = phone_tag.get("href", "")
            phone = href.replace("tel:", "") if href.startswith("tel:") else phone_tag.get_text(strip=True)

        website = web_tag.get("href", "") if web_tag else ""

        leads.append(_make_lead(
            name    = name_tag.get_text(strip=True),
            category= "General Business",
            phone   = phone,
            website = website,
            city    = chamber["city"],
            state   = chamber["state"],
            source  = chamber["name"],
        ))

    return leads

def scrape_all_chambers() -> list:
    all_leads = []
    for ch in CHAMBERS:
        print(f"  Chamber: {ch['name']} ...", end=" ", flush=True)
        leads = scrape_chamber(ch)
        print(f"{len(leads)} businesses")
        all_leads.extend(leads)
    return all_leads


# ─── 10. Deduplication ────────────────────────────────────────────────────────

def _dedup_key(lead: dict) -> str:
    """Primary key: normalized phone. Secondary: normalized name+city."""
    phone = re.sub(r"\D", "", lead.get("phone", ""))
    if len(phone) >= 10:
        return phone[-10:]  # last 10 digits
    name = re.sub(r"\W", "", lead.get("business_name", "")).lower()
    city = lead.get("city", "").lower()
    return f"{name}_{city}"

def dedup(leads: list) -> list:
    seen, out = set(), []
    for lead in leads:
        key = _dedup_key(lead)
        if key and key not in seen:
            seen.add(key)
            out.append(lead)
    return out


# ─── 11. Email enrichment pass ───────────────────────────────────────────────

def enrich_emails(leads: list) -> list:
    """For every lead with a website but no email, try to extract email."""
    needs_email = [l for l in leads if l.get("has_website") == "yes" and not l.get("email")]
    total = len(needs_email)

    if total == 0:
        return leads

    print(f"\n  Extracting emails from {total} websites ...\n")
    lead_map = {id(l): l for l in leads}

    for i, lead in enumerate(needs_email, 1):
        url = lead.get("website", "")
        print(f"  [{i:04d}/{total}] {lead.get('business_name','?')[:40]:<40} {url[:45]}", end=" ", flush=True)
        email = extract_email_from_website(url)
        if email:
            lead["email"]       = email
            lead["email_found"] = "yes"
            print(f"→ {email}")
        else:
            lead["email_found"] = "no"
            print("→ not found")

    # Mark leads with no website
    for lead in leads:
        if not lead.get("email_found") or lead["email_found"] == "pending":
            lead["email_found"] = "yes" if lead.get("email") else "no"

    return leads


# ─── 12. Social media enrichment ─────────────────────────────────────────────

def enrich_social(leads: list) -> list:
    """For leads with a website, scan for social media links."""
    needs = [l for l in leads if l.get("has_website") == "yes" and not l.get("social_media")]
    for lead in needs:
        r = _get(lead["website"], timeout=8)
        if r:
            lead["social_media"] = extract_social(r.text)
    return leads


# ─── 13. CSV output ───────────────────────────────────────────────────────────

def _is_priority(lead: dict) -> bool:
    """High-priority: no website OR review count < 10 OR no email."""
    if lead.get("has_website") == "no":
        return True
    rc = lead.get("review_count", "")
    if rc.isdigit() and int(rc) < 10:
        return True
    if not rc:
        return True
    if lead.get("email_found") == "no":
        return True
    return False

def save_csv(leads: list):
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # All leads
    with open(LEADS_OUTPUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(leads)

    # Priority leads
    priority = [l for l in leads if _is_priority(l)]
    with open(LEADS_PRIORITY, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(priority)

    return len(leads), len(priority)


# ─── 14. Summary report ───────────────────────────────────────────────────────

def print_summary(leads: list, priority_count: int):
    total         = len(leads)
    with_email    = sum(1 for l in leads if l.get("email_found") == "yes")
    no_website    = sum(1 for l in leads if l.get("has_website") == "no")
    with_website  = total - no_website
    by_source     = {}
    by_category   = {}

    for l in leads:
        src = l.get("source", "Unknown")
        cat = l.get("category", "Unknown")
        by_source[src]   = by_source.get(src, 0)   + 1
        by_category[cat] = by_category.get(cat, 0) + 1

    w = 60
    print("\n" + "═" * w)
    print("  SCRAPE COMPLETE — SUMMARY".center(w))
    print("═" * w)
    print(f"\n  Total leads found:      {total:>6,}")
    print(f"  With email address:     {with_email:>6,}  ({with_email/total*100:.0f}%)" if total else "")
    print(f"  With website:           {with_website:>6,}")
    print(f"  No website:             {no_website:>6,}")
    print(f"  Priority leads:         {priority_count:>6,}  (no site / <10 reviews / no email)")

    print(f"\n  BY SOURCE")
    for src, cnt in sorted(by_source.items(), key=lambda x: -x[1]):
        bar = "█" * min(cnt // 5, 30)
        print(f"  {src:<30} {cnt:>5}  {bar}")

    print(f"\n  BY CATEGORY")
    for cat, cnt in sorted(by_category.items(), key=lambda x: -x[1]):
        print(f"  {cat:<25} {cnt:>5}")

    print(f"\n  OUTPUT FILES")
    print(f"  All leads:    {LEADS_OUTPUT}")
    print(f"  Priority:     {LEADS_PRIORITY}")
    print("═" * w + "\n")


# ─── 15. Main orchestrator ────────────────────────────────────────────────────

def run_scraper(
    use_google:   bool = True,
    use_yp:       bool = True,
    use_bbb:      bool = True,
    use_yelp:     bool = False,   # OFF by default — Yelp blocks aggressively
    use_chambers: bool = True,
    enrich_email: bool = True,
    enrich_soc:   bool = False,   # Social enrichment is slow — opt-in
):
    print("\n" + "═" * 60)
    print("  LOCAL BUSINESS LEAD SCRAPER".center(60))
    print(f"  Target: 50-mile radius of Bartlett, TN 38135".center(60))
    print(f"  {len(TARGET_CITIES)} cities × {len(CATEGORIES)} categories".center(60))
    print("═" * 60 + "\n")

    if use_google and not GOOGLE_API_KEY:
        print("  ⚠ GOOGLE_API_KEY not set — Google Places source skipped.\n")
        use_google = False

    all_leads  = []
    cat_items  = list(CATEGORIES.items())
    city_items = TARGET_CITIES

    total_jobs = len(cat_items) * sum(len(v) for _, v in cat_items) * len(city_items)
    job_num    = 0

    for category, terms in cat_items:
        for term in terms:
            for city, state in city_items:
                job_num += 1
                loc = f"{city}, {state}"
                print(f"  [{job_num:04d}] {category:<14} | {term:<28} | {loc}")

                batch = []

                if use_google:
                    gp = scrape_google_places(category, term, city, state)
                    if gp:
                        print(f"         Google Places → {len(gp)}")
                    batch.extend(gp)

                if use_yp:
                    yp = scrape_yellow_pages(category, term, city, state)
                    if yp:
                        print(f"         Yellow Pages  → {len(yp)}")
                    batch.extend(yp)

                if use_bbb:
                    bb = scrape_bbb(category, term, city, state)
                    if bb:
                        print(f"         BBB           → {len(bb)}")
                    batch.extend(bb)

                if use_yelp:
                    yl = scrape_yelp(category, term, city, state)
                    if yl:
                        print(f"         Yelp          → {len(yl)}")
                    batch.extend(yl)

                all_leads.extend(batch)

    # Chamber directories (not category-filtered)
    if use_chambers:
        print("\n  ── Chamber directories ──")
        chamber_leads = scrape_all_chambers()
        all_leads.extend(chamber_leads)

    print(f"\n  Raw total: {len(all_leads)} leads  →  deduplicating ...")
    all_leads = dedup(all_leads)
    print(f"  After dedup: {len(all_leads)} leads")

    # Email enrichment
    if enrich_email:
        all_leads = enrich_emails(all_leads)

    # Social media enrichment (slow — disabled by default)
    if enrich_soc:
        print(f"\n  Enriching social media presence ...")
        all_leads = enrich_social(all_leads)

    # Save
    total_count, priority_count = save_csv(all_leads)
    print_summary(all_leads, priority_count)

    return all_leads


# ─── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Local Business Lead Scraper — Bartlett, TN 50-mile radius")
    parser.add_argument("--no-google",   action="store_true", help="Skip Google Places")
    parser.add_argument("--no-yp",       action="store_true", help="Skip Yellow Pages")
    parser.add_argument("--no-bbb",      action="store_true", help="Skip BBB")
    parser.add_argument("--yelp",        action="store_true", help="Enable Yelp (slow, may be blocked)")
    parser.add_argument("--no-chambers", action="store_true", help="Skip chamber directories")
    parser.add_argument("--no-email",    action="store_true", help="Skip email enrichment")
    parser.add_argument("--social",      action="store_true", help="Enable social media enrichment (slow)")
    parser.add_argument("--fast",        action="store_true", help="Google + email only (fastest run)")

    args = parser.parse_args()

    if args.fast:
        run_scraper(
            use_google=True, use_yp=False, use_bbb=False,
            use_yelp=False, use_chambers=False, enrich_email=True,
        )
    else:
        run_scraper(
            use_google   = not args.no_google,
            use_yp       = not args.no_yp,
            use_bbb      = not args.no_bbb,
            use_yelp     = args.yelp,
            use_chambers = not args.no_chambers,
            enrich_email = not args.no_email,
            enrich_soc   = args.social,
        )
