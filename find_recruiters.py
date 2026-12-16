#!/usr/bin/env python3
"""
find_recruiters.py — Find people who can plausibly hire you at a company (CLI).

Searches for recruiters, talent acquisition, HR, founders/co-founders, and
engineering/hiring managers — not regular employees. Falls back to scanning
all employees (filtered the same way) only for small companies with no
dedicated recruiter/HR title.

Prefer a GUI with AI-drafted emails/LinkedIn messages? Run `python3 app.py` instead
— same underlying logic (finder_core.py), with a desktop window.

Setup:
  1. npm install -g firecrawl-cli
  2. Get a free API key at https://www.firecrawl.dev (1,000 credits/month, no card)
  3. export FIRECRAWL_API_KEY="your-key-here" (or run app.py once to save it)

Cost: fixed at 12 Firecrawl credits per company (6 role queries x 2 credits),
  up to 18 for small companies needing the all-employees fallback.

Usage:
  python3 find_recruiters.py "Stripe" --website stripe.com
  python3 find_recruiters.py "Evenica" --out contacts.csv
"""
import argparse
import sys
from pathlib import Path

import finder_core as core


def main():
    parser = argparse.ArgumentParser(description="Find people who can plausibly hire you at a company.")
    parser.add_argument("company", help="Company name, e.g. 'Stripe'")
    parser.add_argument("--website", default="", help="Company website/domain (stored for reference, optional)")
    parser.add_argument("--out", default="contacts.csv", help="Output CSV path (appended to if it already exists)")
    args = parser.parse_args()

    api_key = core.get_api_key()
    if not api_key:
        print("ERROR: Set the FIRECRAWL_API_KEY environment variable first (or run the desktop app once to save it).", file=sys.stderr)
        sys.exit(1)

    credits = core.estimate_credits()
    print(f"Searching for decision-makers at '{args.company}' "
          f"(~{credits['best']} credits, up to {credits['worst']} if the all-employees fallback kicks in)...")

    rows = core.search_company(
        args.company, args.website, api_key,
        on_progress=lambda msg: print(f"  -> {msg}"),
    )

    print(f"Found {len(rows)} contact(s).")
    if not rows:
        print("No recruiter/HR/founder/manager titles found for this company even with the all-employees fallback.")
        return

    out_path = Path(args.out)
    core.append_contacts(rows, out_path)

    print(f"Appended to {out_path.resolve()}")
    print("\nNext steps:")
    print("  1. Open the CSV, pick who to contact.")
    print("  2. For each linkedin_url, use https://mailmeteor.com/tools/linkedin-email-finder to get their email.")
    print("  3. For AI-drafted emails/LinkedIn messages tailored per contact, use the desktop app (`python3 app.py`) instead.")


if __name__ == "__main__":
    main()
