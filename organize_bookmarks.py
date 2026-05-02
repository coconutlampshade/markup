#!/usr/bin/env python3
"""Organize Twitter/X bookmarks into a directory tree.

Accepts either:
  - a `bookmark.js` file from a Twitter data export (the file under
    `data/bookmark.js` that begins with `window.YTD.bookmark.part0 = [...]`)
  - a plain JSON file containing the same array

Each bookmark is written as a Markdown file under
  <output>/<group>/<tweet_id>.md
where <group> is the author handle (default), the year-month, or the domain
of the first link in the tweet.

Usage:
  python organize_bookmarks.py bookmark.js -o bookmarks/
  python organize_bookmarks.py bookmark.js -o bookmarks/ --group by-month
  python organize_bookmarks.py bookmark.js -o bookmarks/ --group by-domain
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

JS_PREFIX_RE = re.compile(r"^\s*window\.YTD\.bookmark\.part\d+\s*=\s*", re.MULTILINE)
URL_RE = re.compile(r"https?://[^\s)]+")
HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def load_bookmarks(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    text = JS_PREFIX_RE.sub("", text, count=1)
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON array, got {type(data).__name__}")
    out = []
    for entry in data:
        # Twitter export wraps each row in {"tweet": {...}} or {"bookmark": {...}}
        if isinstance(entry, dict):
            if "tweet" in entry and isinstance(entry["tweet"], dict):
                out.append(entry["tweet"])
            elif "bookmark" in entry and isinstance(entry["bookmark"], dict):
                out.append(entry["bookmark"])
            else:
                out.append(entry)
    return out


def parse_created_at(value: str | None) -> datetime | None:
    if not value:
        return None
    # Twitter export format: "Wed Oct 04 16:23:11 +0000 2023"
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def author_handle(bookmark: dict) -> str:
    for key in ("screen_name", "user_screen_name", "author_handle"):
        val = bookmark.get(key)
        if isinstance(val, str) and HANDLE_RE.match(val):
            return val
    user = bookmark.get("user")
    if isinstance(user, dict):
        val = user.get("screen_name")
        if isinstance(val, str) and HANDLE_RE.match(val):
            return val
    # Fall back to extracting the handle from the expanded URL.
    url = bookmark.get("expanded_url") or bookmark.get("url") or ""
    match = re.match(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/([^/]+)/", url)
    if match and HANDLE_RE.match(match.group(1)):
        return match.group(1)
    return "unknown"


def first_domain(text: str) -> str | None:
    match = URL_RE.search(text)
    if not match:
        return None
    host = urlparse(match.group(0)).hostname
    if not host:
        return None
    return host.lower().removeprefix("www.")


def group_for(bookmark: dict, mode: str) -> str:
    if mode == "by-author":
        return author_handle(bookmark)
    if mode == "by-month":
        dt = parse_created_at(bookmark.get("created_at"))
        return dt.strftime("%Y-%m") if dt else "undated"
    if mode == "by-domain":
        text = bookmark.get("full_text") or bookmark.get("text") or ""
        return first_domain(text) or "no-link"
    raise ValueError(f"Unknown grouping mode: {mode}")


def safe_segment(name: str) -> str:
    cleaned = SAFE_NAME_RE.sub("_", name).strip("._-")
    return cleaned or "unknown"


def render_markdown(bookmark: dict) -> str:
    tweet_id = bookmark.get("id_str") or bookmark.get("id") or ""
    handle = author_handle(bookmark)
    text = bookmark.get("full_text") or bookmark.get("text") or ""
    created = bookmark.get("created_at") or ""
    url = bookmark.get("expanded_url")
    if not url and tweet_id and handle != "unknown":
        url = f"https://x.com/{handle}/status/{tweet_id}"

    lines = ["---"]
    lines.append(f"id: {tweet_id}")
    lines.append(f"author: {handle}")
    if created:
        lines.append(f"created_at: {created}")
    if url:
        lines.append(f"url: {url}")
    lines.append("---")
    lines.append("")
    lines.append(text.strip())
    lines.append("")
    return "\n".join(lines)


def organize(bookmarks: list[dict], output: Path, mode: str) -> tuple[int, int]:
    written = 0
    skipped = 0
    for bookmark in bookmarks:
        tweet_id = bookmark.get("id_str") or bookmark.get("id")
        if not tweet_id:
            skipped += 1
            continue
        group = safe_segment(group_for(bookmark, mode))
        directory = output / group
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{safe_segment(str(tweet_id))}.md"
        path.write_text(render_markdown(bookmark), encoding="utf-8")
        written += 1
    return written, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", type=Path, help="Path to bookmark.js or bookmarks.json")
    parser.add_argument("-o", "--output", type=Path, default=Path("bookmarks"), help="Output directory (default: bookmarks/)")
    parser.add_argument(
        "--group",
        choices=("by-author", "by-month", "by-domain"),
        default="by-author",
        help="How to group bookmarks into subdirectories (default: by-author)",
    )
    args = parser.parse_args(argv)

    if not args.input.exists():
        parser.error(f"input file does not exist: {args.input}")

    bookmarks = load_bookmarks(args.input)
    args.output.mkdir(parents=True, exist_ok=True)
    written, skipped = organize(bookmarks, args.output, args.group)
    print(f"Wrote {written} bookmarks to {args.output} (skipped {skipped} without an id)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
