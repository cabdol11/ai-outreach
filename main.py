"""
AI Outreach System — Main Orchestrator
Run the full pipeline or individual phases.

Usage:
  python main.py --all              # Full pipeline: scrape → score → generate → send
  python main.py --scrape           # Scrape new leads from Google Places
  python main.py --score            # Score leads with Claude AI
  python main.py --generate         # Generate personalized cold emails
  python main.py --send             # Send emails via SendGrid
  python main.py --send --dry-run   # Preview emails without sending
  python main.py --send --to me@email.com  # Test-send all to one address
  python main.py --dashboard        # Show outreach performance dashboard
  python main.py --status           # Show pipeline status summary
"""

import argparse
import os
import sys
from datetime import datetime


def _check_env():
    """Verify required environment variables are set."""
    from config import GOOGLE_API_KEY, ANTHROPIC_API_KEY, SENDGRID_API_KEY, FROM_EMAIL
    issues = []
    if not GOOGLE_API_KEY:
        issues.append("GOOGLE_API_KEY")
    if not ANTHROPIC_API_KEY:
        issues.append("ANTHROPIC_API_KEY")
    if not SENDGRID_API_KEY:
        issues.append("SENDGRID_API_KEY")
    if not FROM_EMAIL:
        issues.append("FROM_EMAIL")
    return issues


def _pipeline_status():
    """Show a summary of each pipeline stage."""
    import csv
    from config import LEADS_RAW, LEADS_SCORED, MIN_AI_SCORE, OUTREACH_LOG

    SEND_LOG = "data/send_log.csv"

    def _count_csv(path, filter_fn=None):
        if not os.path.exists(path):
            return 0
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
            return sum(1 for r in rows if filter_fn is None or filter_fn(r))

    raw_count     = _count_csv(LEADS_RAW)
    scored_count  = _count_csv(LEADS_SCORED)
    qualified     = _count_csv(LEADS_SCORED, lambda r: int(r.get("ai_score", 0)) >= MIN_AI_SCORE)
    generated     = _count_csv(OUTREACH_LOG, lambda r: bool(r.get("email_subject")))
    sent          = _count_csv(SEND_LOG, lambda r: r.get("status") == "sent")

    w = 55
    print("\n" + "═" * w)
    print("  AI OUTREACH — PIPELINE STATUS".center(w))
    print("═" * w)
    print(f"\n  {'Stage':<30} {'Count':>10}")
    print(f"  {'-'*30} {'-'*10}")
    print(f"  {'1. Leads scraped':<30} {raw_count:>10,}")
    print(f"  {'2. Leads scored':<30} {scored_count:>10,}")
    print(f"  {'3. Qualified (≥6)':<30} {qualified:>10,}")
    print(f"  {'4. Emails generated':<30} {generated:>10,}")
    print(f"  {'5. Emails sent':<30} {sent:>10,}")
    print(f"\n  Conversion: {(sent/raw_count*100):.1f}% of raw leads sent" if raw_count else "")
    print("═" * w + "\n")


def main():
    parser = argparse.ArgumentParser(
        description="AI Outreach System — Tennessee B2B Lead Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    parser.add_argument("--all",      action="store_true", help="Run full pipeline")
    parser.add_argument("--scrape",   action="store_true", help="Scrape leads from Google Places")
    parser.add_argument("--score",    action="store_true", help="Score leads with Claude AI")
    parser.add_argument("--generate", action="store_true", help="Generate cold emails with Claude AI")
    parser.add_argument("--send",     action="store_true", help="Send emails via SendGrid")
    parser.add_argument("--dashboard",action="store_true", help="Show outreach performance dashboard")
    parser.add_argument("--status",   action="store_true", help="Show pipeline status summary")
    parser.add_argument("--dry-run",  action="store_true", help="Preview emails without sending")
    parser.add_argument("--to",       metavar="EMAIL",     help="Route all sends to this address (testing)")

    args = parser.parse_args()

    # Default to status if no flags given
    if not any([args.all, args.scrape, args.score, args.generate,
                args.send, args.dashboard, args.status]):
        _pipeline_status()
        parser.print_help()
        return

    # ── Status only ───────────────────────────────────────────────────────────
    if args.status:
        _pipeline_status()
        return

    # ── Dashboard only ────────────────────────────────────────────────────────
    if args.dashboard:
        from tracker import run_dashboard
        run_dashboard()
        return

    # ── Environment check ─────────────────────────────────────────────────────
    missing = _check_env()
    if missing:
        print(f"\n  ✗ Missing environment variables: {', '.join(missing)}")
        print(f"  Copy .env.template → .env and fill in your keys.\n")
        sys.exit(1)

    start_time = datetime.now()
    print(f"\n  AI Outreach System — {start_time.strftime('%Y-%m-%d %H:%M')}")
    print(f"  " + "─" * 50)

    # ── Scrape ────────────────────────────────────────────────────────────────
    if args.all or args.scrape:
        print("\n  [PHASE 1] Scraping leads from Google Places...")
        from scraper import run_scraper
        new_leads = run_scraper()
        print(f"\n  Phase 1 complete — {new_leads} new leads scraped.")

    # ── Score ─────────────────────────────────────────────────────────────────
    if args.all or args.score:
        print("\n  [PHASE 2] Scoring leads with Claude AI...")
        from scorer import run_scorer
        qualified = run_scorer()
        print(f"\n  Phase 2 complete — {qualified} qualified leads.")

    # ── Generate ──────────────────────────────────────────────────────────────
    if args.all or args.generate:
        print("\n  [PHASE 3] Generating personalized emails with Claude AI...")
        from email_gen import run_email_gen
        generated = run_email_gen()
        print(f"\n  Phase 3 complete — {generated} emails generated.")

    # ── Send ──────────────────────────────────────────────────────────────────
    if args.all or args.send:
        print("\n  [PHASE 4] Sending emails via SendGrid...")
        from sender import run_sender
        sent = run_sender(
            to_email_override=args.to,
            dry_run=args.dry_run,
        )
        if not args.dry_run:
            print(f"\n  Phase 4 complete — {sent} emails sent.")

    # ── Final status ──────────────────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).seconds
    print(f"\n  Pipeline finished in {elapsed}s.")
    _pipeline_status()


if __name__ == "__main__":
    main()
