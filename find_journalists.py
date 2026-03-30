#!/usr/bin/env python3
"""
find_journalists.py — Find journalists covering a topic and export to CSV.

Usage:
  python find_journalists.py "keyword"
  python find_journalists.py "keyword1" "keyword2" "keyword3"
  python find_journalists.py --domain https://example.com
"""

import argparse
import csv
import os
import re
import sys
from datetime import date
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()

from scraper import scrape_keyword
from email_finder import find_email


def _safe_slug(text: str) -> str:
    """Convert text to a filesystem-safe slug."""
    slug = re.sub(r"[^\w\s-]", "", text.lower())
    slug = re.sub(r"[\s_-]+", "_", slug).strip("_")
    return slug[:40]


def run(keywords: list[str], output_slug: str) -> None:
    today = date.today().strftime("%Y-%m-%d")
    output_file = f"journalists_{output_slug}_{today}.csv"

    # --- Scrape ---
    all_results: list[dict] = []
    seen_names: set[str] = set()

    for keyword in keywords:
        print(f"\n[SEARCHING] {keyword}...")

        def _progress(current, total, found):
            pass  # progress is shown per-journalist below

        results = scrape_keyword(keyword, max_results=15, progress_callback=_progress)

        for r in results:
            name = r["name"]
            name_key = name.lower()
            if name_key not in seen_names:
                seen_names.add(name_key)
                all_results.append(r)
                print(f"[FOUND] {name} — {r.get('publication', 'unknown')}")

    if not all_results:
        print("\nNo journalists found. Try different keywords.")
        sys.exit(0)

    print(f"\n[DONE] Found {len(all_results)} unique journalists. Running email finder...")

    # --- Email finding ---
    for j in all_results:
        if j.get("email"):
            continue  # already found in article HTML
        publication = j.get("publication", "")
        if not publication:
            continue
        result = find_email(j["name"], publication)
        if result["email"]:
            j["email"] = result["email"]
            j["email_verified"] = result.get("verified", False)
            status = "verified ✓" if result.get("verified") else "unverified"
            print(f"[EMAIL] {result['email']} — {status}")

    # --- Write CSV ---
    fieldnames = ["name", "publication", "article_title", "article_url", "email"]
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for j in all_results:
            writer.writerow({
                "name": j.get("name", ""),
                "publication": j.get("publication", ""),
                "article_title": j.get("article_title", ""),
                "article_url": j.get("article_url", ""),
                "email": j.get("email", ""),
            })

    print(f"\n[OUTPUT] {len(all_results)} journalists saved to {output_file}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Find journalists covering a topic and export to CSV.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python find_journalists.py "cybersecurity"
  python find_journalists.py "fintech" "payments" "banking regulation"
  python find_journalists.py --domain https://example.com
        """,
    )
    parser.add_argument(
        "keywords",
        nargs="*",
        metavar="KEYWORD",
        help="One or more search keywords",
    )
    parser.add_argument(
        "--domain",
        metavar="URL",
        help="Analyze a domain URL (requires ANTHROPIC_API_KEY)",
    )

    args = parser.parse_args()

    if args.domain:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print(
                "Domain analysis requires an Anthropic API key. "
                "Add ANTHROPIC_API_KEY to your .env file to unlock this feature."
            )
            sys.exit(1)
        from domain_analyzer import analyze_domain
        result = analyze_domain(args.domain)
        keywords = result.get("keywords", [])
        if not keywords:
            print("[ERROR] No keywords generated from domain analysis.")
            sys.exit(1)
        netloc = urlparse(args.domain).netloc or args.domain
        output_slug = _safe_slug(netloc.lstrip("www.").split(".")[0])

    elif args.keywords:
        keywords = args.keywords
        output_slug = _safe_slug("_".join(args.keywords[:2]))

    else:
        parser.print_help()
        sys.exit(1)

    run(keywords, output_slug)


if __name__ == "__main__":
    main()
