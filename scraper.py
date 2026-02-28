"""
AI Outreach System — Lead Scraper
Uses Google Places Text Search API to find businesses in Tennessee.
"""

import csv
import os
import time
import requests
from datetime import datetime
from config import (
    GOOGLE_API_KEY, TN_CITIES, INDUSTRIES,
    LEADS_RAW, DATA_DIR, SCRAPE_DELAY, SCRAPE_RETRIES
)

PLACES_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
FIELDS_URL = "https://maps.googleapis.com/maps/api/place/details/json"

RAW_COLUMNS = [
    "place_id", "business_name", "address", "phone", "website",
    "rating", "review_count", "industry", "city", "scraped_at"
]


def _ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def _load_existing_place_ids() -> set:
    """Return set of already-scraped place_ids to avoid duplicates."""
    if not os.path.exists(LEADS_RAW):
        return set()
    with open(LEADS_RAW, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return {row["place_id"] for row in reader if row.get("place_id")}


def _fetch_places(query: str, city: str, attempt: int = 1) -> list:
    """Fetch up to 20 results from Google Places Text Search."""
    params = {
        "query":  f"{query} in {city}",
        "key":    GOOGLE_API_KEY,
        "type":   "establishment",
    }
    try:
        resp = requests.get(PLACES_URL, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        status = data.get("status", "")

        if status == "OK":
            return data.get("results", [])
        elif status == "ZERO_RESULTS":
            return []
        elif status in ("OVER_QUERY_LIMIT", "REQUEST_DENIED"):
            print(f"  ✗ API error: {status}")
            return []
        else:
            if attempt < SCRAPE_RETRIES:
                time.sleep(2 ** attempt)
                return _fetch_places(query, city, attempt + 1)
            return []

    except requests.RequestException as e:
        if attempt < SCRAPE_RETRIES:
            print(f"  ⚠ Request failed ({e}), retrying {attempt}/{SCRAPE_RETRIES}...")
            time.sleep(2 ** attempt)
            return _fetch_places(query, city, attempt + 1)
        print(f"  ✗ Failed after {SCRAPE_RETRIES} attempts: {e}")
        return []


def _fetch_phone_website(place_id: str) -> tuple:
    """Fetch phone + website from Place Details API."""
    params = {
        "place_id": place_id,
        "fields":   "formatted_phone_number,website",
        "key":      GOOGLE_API_KEY,
    }
    try:
        resp = requests.get(FIELDS_URL, params=params, timeout=10)
        resp.raise_for_status()
        result = resp.json().get("result", {})
        return (
            result.get("formatted_phone_number", ""),
            result.get("website", ""),
        )
    except Exception:
        return ("", "")


def _parse_lead(place: dict, industry: str, city: str) -> dict:
    """Convert a Places API result into a lead dict."""
    place_id = place.get("place_id", "")
    phone, website = _fetch_phone_website(place_id)
    time.sleep(SCRAPE_DELAY)

    return {
        "place_id":      place_id,
        "business_name": place.get("name", ""),
        "address":       place.get("formatted_address", ""),
        "phone":         phone,
        "website":       website,
        "rating":        place.get("rating", ""),
        "review_count":  place.get("user_ratings_total", ""),
        "industry":      industry,
        "city":          city.replace(", TN", ""),
        "scraped_at":    datetime.now().isoformat(),
    }


def _append_leads(leads: list):
    """Append leads to CSV, writing header if file is new."""
    file_exists = os.path.exists(LEADS_RAW)
    with open(LEADS_RAW, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RAW_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerows(leads)


def run_scraper(cities: list = None, industries: dict = None):
    """
    Main scraper entry point.
    Iterates all cities × all industry search terms.
    """
    _ensure_data_dir()

    if not GOOGLE_API_KEY:
        print("✗ GOOGLE_API_KEY not set. Add it to your .env file.")
        return 0

    cities     = cities or TN_CITIES
    industries = industries or INDUSTRIES
    seen_ids   = _load_existing_place_ids()
    total_new  = 0

    print(f"\n  Starting scrape — {len(cities)} cities × {len(industries)} industries")
    print(f"  Existing leads: {len(seen_ids)}\n")

    for city in cities:
        city_leads = []
        for industry, search_terms in industries.items():
            for term in search_terms:
                print(f"  Scraping [{industry}] '{term}' in {city}...", end=" ", flush=True)
                results = _fetch_places(term, city)
                new = 0
                for place in results:
                    pid = place.get("place_id", "")
                    if pid and pid not in seen_ids:
                        lead = _parse_lead(place, industry, city)
                        city_leads.append(lead)
                        seen_ids.add(pid)
                        new += 1
                print(f"found {len(results)}, {new} new")
                time.sleep(SCRAPE_DELAY)

        if city_leads:
            _append_leads(city_leads)
            total_new += len(city_leads)
            print(f"  ✓ Saved {len(city_leads)} leads from {city}\n")

    print(f"\n  Scrape complete. Total new leads: {total_new}")
    print(f"  Saved to: {LEADS_RAW}")
    return total_new


if __name__ == "__main__":
    run_scraper()
