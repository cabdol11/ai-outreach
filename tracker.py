"""
AI Outreach System — Outreach Tracker
Tracks send/reply/conversion pipeline and prints performance reports.
"""

import csv
import os
from collections import defaultdict
from datetime import datetime, date, timedelta
from config import OUTREACH_LOG, MIN_AI_SCORE

SEND_LOG     = "data/send_log.csv"
REPLY_LOG    = "data/reply_log.csv"

REPLY_COLUMNS = ["place_id", "business_name", "replied_at", "reply_type", "notes"]


# ─── Data Loaders ─────────────────────────────────────────────────────────────

def _load_send_log() -> list:
    if not os.path.exists(SEND_LOG):
        return []
    with open(SEND_LOG, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _load_reply_log() -> list:
    if not os.path.exists(REPLY_LOG):
        return []
    with open(REPLY_LOG, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _load_scored_leads() -> list:
    if not os.path.exists(OUTREACH_LOG):
        return []
    with open(OUTREACH_LOG, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ─── Reply Logging ────────────────────────────────────────────────────────────

def log_reply(place_id: str, business_name: str, reply_type: str = "interested", notes: str = ""):
    """
    Manually log a reply from a lead.
    reply_type: interested | not_interested | unsubscribe | booked | closed
    """
    file_exists = os.path.exists(REPLY_LOG)
    with open(REPLY_LOG, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=REPLY_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerow({
            "place_id":      place_id,
            "business_name": business_name,
            "replied_at":    datetime.now().isoformat(),
            "reply_type":    reply_type,
            "notes":         notes,
        })
    print(f"  ✓ Logged reply: {business_name} → {reply_type}")


# ─── Stats ────────────────────────────────────────────────────────────────────

def _compute_stats() -> dict:
    sends   = _load_send_log()
    replies = _load_reply_log()

    reply_ids = {r["place_id"] for r in replies}
    reply_by_type = defaultdict(int)
    for r in replies:
        reply_by_type[r.get("reply_type", "unknown")] += 1

    sent_ok   = [s for s in sends if s.get("status") == "sent"]
    sent_skip = [s for s in sends if s.get("status") != "sent"]

    # By industry
    industry_counts = defaultdict(lambda: {"sent": 0, "replied": 0})
    for s in sent_ok:
        ind = s.get("industry", "Unknown")
        industry_counts[ind]["sent"] += 1
        if s.get("place_id") in reply_ids:
            industry_counts[ind]["replied"] += 1

    # Last 7 days
    cutoff = (date.today() - timedelta(days=7)).isoformat()
    recent = [s for s in sent_ok if s.get("sent_at", "") >= cutoff]

    total_sent     = len(sent_ok)
    total_replied  = len(replies)
    reply_rate     = (total_replied / total_sent * 100) if total_sent else 0
    booked         = reply_by_type.get("booked", 0)
    closed         = reply_by_type.get("closed", 0)
    book_rate      = (booked / total_sent * 100) if total_sent else 0

    return {
        "total_sent":     total_sent,
        "total_skipped":  len(sent_skip),
        "total_replied":  total_replied,
        "reply_rate":     reply_rate,
        "booked":         booked,
        "closed":         closed,
        "book_rate":      book_rate,
        "by_type":        dict(reply_by_type),
        "by_industry":    dict(industry_counts),
        "last_7_days":    len(recent),
    }


# ─── Dashboard ────────────────────────────────────────────────────────────────

def run_dashboard():
    """Print a full outreach performance dashboard."""
    s = _compute_stats()

    w = 60
    print("\n" + "═" * w)
    print("  OUTREACH TRACKER DASHBOARD".center(w))
    print("═" * w)

    print(f"\n  PIPELINE SUMMARY")
    print(f"  {'Emails sent:':<25} {s['total_sent']}")
    print(f"  {'Emails skipped:':<25} {s['total_skipped']}  (no email found)")
    print(f"  {'Replies received:':<25} {s['total_replied']}")
    print(f"  {'Reply rate:':<25} {s['reply_rate']:.1f}%")
    print(f"  {'Calls booked:':<25} {s['booked']}")
    print(f"  {'Deals closed:':<25} {s['closed']}")
    print(f"  {'Booking rate:':<25} {s['book_rate']:.1f}%")
    print(f"  {'Sent (last 7 days):':<25} {s['last_7_days']}")

    if s["by_type"]:
        print(f"\n  REPLIES BY TYPE")
        for rtype, count in sorted(s["by_type"].items(), key=lambda x: -x[1]):
            bar = "█" * count
            print(f"  {rtype:<20} {count:>4}  {bar}")

    if s["by_industry"]:
        print(f"\n  PERFORMANCE BY INDUSTRY")
        print(f"  {'Industry':<20} {'Sent':>6} {'Replied':>8} {'Rate':>7}")
        print(f"  {'-'*20} {'-'*6} {'-'*8} {'-'*7}")
        rows = sorted(
            s["by_industry"].items(),
            key=lambda x: x[1]["sent"],
            reverse=True
        )
        for ind, d in rows:
            rate = (d["replied"] / d["sent"] * 100) if d["sent"] else 0
            print(f"  {ind:<20} {d['sent']:>6} {d['replied']:>8} {rate:>6.1f}%")

    print("\n" + "═" * w + "\n")


def run_replies():
    """List all logged replies."""
    replies = _load_reply_log()
    if not replies:
        print("  No replies logged yet.")
        return

    print(f"\n  REPLY LOG ({len(replies)} entries)\n")
    print(f"  {'Business':<35} {'Type':<16} {'Date':<12} Notes")
    print(f"  {'-'*35} {'-'*16} {'-'*12} {'-'*20}")
    for r in sorted(replies, key=lambda x: x.get("replied_at", ""), reverse=True):
        dt   = r.get("replied_at", "")[:10]
        name = r.get("business_name", "?")[:34]
        rtyp = r.get("reply_type", "")[:15]
        note = r.get("notes", "")[:30]
        print(f"  {name:<35} {rtyp:<16} {dt:<12} {note}")
    print()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Outreach Tracker")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("dashboard", help="Show performance dashboard")
    sub.add_parser("replies",   help="List all logged replies")

    rp = sub.add_parser("log-reply", help="Log a reply from a lead")
    rp.add_argument("place_id")
    rp.add_argument("business_name")
    rp.add_argument("--type", dest="reply_type", default="interested",
                    choices=["interested", "not_interested", "unsubscribe", "booked", "closed"])
    rp.add_argument("--notes", default="")

    args = parser.parse_args()

    if args.cmd == "dashboard":
        run_dashboard()
    elif args.cmd == "replies":
        run_replies()
    elif args.cmd == "log-reply":
        log_reply(args.place_id, args.business_name, args.reply_type, args.notes)
    else:
        run_dashboard()
