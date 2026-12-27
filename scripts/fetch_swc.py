"""
Step 4a: download Saturday Walkers Club day-walk pages for offline use.

What it does:
  1. Downloads the day-walk list page (one page listing every walk).
  2. Finds the link to each walk's own page.
  3. Downloads each walk page, slowly (a few seconds apart), into a local folder.

Pages already saved are skipped, so you can stop it and re-run any time,
and monthly refreshes only fetch new walks.

Run:  pip install requests beautifulsoup4
      python scripts/fetch_swc.py --limit 5      # quick test: list page + 5 walks
      python scripts/fetch_swc.py                # everything (~400 pages, ~25 min)
      python scripts/fetch_swc.py --refresh-list # re-download the list page first

Saved to:
  cache/swc/walk_list.html
  cache/swc/walks/<walk-name>.html
"""

import argparse
import random
import re
import sys
import time
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://www.walkingclub.org.uk"
LIST_URL = BASE + "/walk/"

CACHE = Path("cache/swc")
LIST_FILE = CACHE / "walk_list.html"
WALK_DIR = CACHE / "walks"

# Tells the site owners who is asking and where to find us.
USER_AGENT = ("RailWalksIndex/0.1 (non-commercial walk directory; "
              "+https://github.com/malachybuck/railwalks)")

DELAY_SECONDS = (3, 5)   # random wait between requests, in seconds

# A walk page link looks like /walk/glynde-to-seaford (optionally with trailing slash)
WALK_LINK = re.compile(r"^/walk/([a-z0-9][a-z0-9-]*)/?$")

NOT_WALKS = {"new-walk"}   # the "Create a New Walk" form


def polite_wait():
    time.sleep(random.uniform(*DELAY_SECONDS))


def make_session():
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def check_robots(session):
    """Stop if the site's robots.txt asks scripts not to read the walk pages."""
    rp = robotparser.RobotFileParser()
    try:
        r = session.get(BASE + "/robots.txt", timeout=30)
    except requests.RequestException as e:
        sys.exit(f"Couldn't read robots.txt ({e}). Stopping.")
    if r.status_code == 404:
        rp.parse([])            # no robots.txt means no restrictions
    elif r.ok:
        rp.parse(r.text.splitlines())
    else:
        sys.exit(f"robots.txt returned HTTP {r.status_code}. Stopping.")
    if not rp.can_fetch(USER_AGENT, LIST_URL):
        sys.exit("robots.txt asks scripts not to read /walk/ pages. Stopping.")
    print("robots.txt allows /walk/ pages.")


def fetch(session, url, retries=3):
    for attempt in range(1, retries + 1):
        try:
            r = session.get(url, timeout=60)
            if r.status_code == 200:
                return r.text
            if r.status_code == 404:
                print(f"  not found: {url}")
                return None
            if r.status_code in (401, 403, 429):
                sys.exit(f"The site refused us (HTTP {r.status_code}) at {url}. "
                         "Stopping rather than pushing on.")
            print(f"  HTTP {r.status_code} for {url} (attempt {attempt})")
        except requests.RequestException as e:
            print(f"  error for {url}: {e} (attempt {attempt})")
        time.sleep(10 * attempt)   # back off before retrying
    return None


def walk_slugs(list_html):
    """Return the unique walk page names linked from the list page, in page order."""
    soup = BeautifulSoup(list_html, "html.parser")
    slugs = []
    for a in soup.find_all("a", href=True):
        url = urlparse(urljoin(BASE, a["href"]))
        if url.netloc not in ("www.walkingclub.org.uk", "walkingclub.org.uk"):
            continue
        m = WALK_LINK.match(url.path)
        if m and m.group(1) not in NOT_WALKS and m.group(1) not in slugs:
            slugs.append(m.group(1))
    return slugs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="only download this many new walk pages")
    ap.add_argument("--list-only", action="store_true", help="download only the list page")
    ap.add_argument("--refresh-list", action="store_true", help="re-download the list page")
    args = ap.parse_args()

    WALK_DIR.mkdir(parents=True, exist_ok=True)
    session = make_session()
    check_robots(session)

    # 1. The list page
    if args.refresh_list or not LIST_FILE.exists():
        print(f"Downloading walk list: {LIST_URL}")
        html = fetch(session, LIST_URL)
        if not html:
            sys.exit("Couldn't download the walk list. Stopping.")
        LIST_FILE.write_text(html, encoding="utf-8")
        polite_wait()
    else:
        print(f"Using saved list page {LIST_FILE} (use --refresh-list to update)")

    slugs = walk_slugs(LIST_FILE.read_text(encoding="utf-8"))
    print(f"Found {len(slugs)} walk links on the list page.")
    if not slugs:
        sys.exit("No walk links found - the page layout may have changed. "
                 "Send the saved walk_list.html to Claude to adjust the script.")

    if args.list_only:
        return

    # 2. Each walk page
    todo = [s for s in slugs if not (WALK_DIR / f"{s}.html").exists()]
    print(f"{len(slugs) - len(todo)} already saved, {len(todo)} to download.")
    if args.limit:
        todo = todo[: args.limit]

    for i, slug in enumerate(todo, 1):
        url = f"{BASE}/walk/{slug}"
        print(f"[{i}/{len(todo)}] {slug}")
        html = fetch(session, url)
        if html:
            (WALK_DIR / f"{slug}.html").write_text(html, encoding="utf-8")
        if i < len(todo):
            polite_wait()

    saved = len(list(WALK_DIR.glob("*.html")))
    print(f"\nDone. {saved} walk pages saved in {WALK_DIR}")


if __name__ == "__main__":
    main()
