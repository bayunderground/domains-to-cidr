#!/usr/bin/env python3
"""Replace urls.txt with every request URL from the top-level .har and .jsonl files.

.har files are Chrome DevTools network exports. .jsonl files are line-per-event
logs; only "request" events contribute URLs.

Each file that is read successfully is deleted after urls.txt is written.
Files that cannot be parsed are kept and reported. If there are no input files,
urls.txt is left unchanged.
"""
from pathlib import Path
import json
import sys

BASE = Path(__file__).resolve().parent
OUTPUT = BASE / "urls.txt"


def read_har_urls(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return [entry["request"]["url"] for entry in data["log"]["entries"]]


def read_jsonl_urls(path):
    urls = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("event") == "request":
            urls.append(event["url"])
    return urls


READERS = {".har": read_har_urls, ".jsonl": read_jsonl_urls}


def main():
    input_files = sorted(
        path
        for path in BASE.iterdir()
        if path.is_file() and path.suffix in READERS
    )
    if not input_files:
        print("No .har or .jsonl files found; urls.txt unchanged.")
        return

    urls = []
    readable = []
    failed = []

    for path in input_files:
        try:
            urls.extend(READERS[path.suffix](path))
            readable.append(path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failed.append((path, exc))

    if readable:
        distinct = list(dict.fromkeys(url for url in urls if url))
        OUTPUT.write_text("".join(f"{url}\n" for url in distinct), encoding="utf-8")
        print(f"Input files read: {len(readable)}")
        print(f"Distinct URLs written to {OUTPUT.name}: {len(distinct)}")

        for path in readable:
            path.unlink()
            print(f"Deleted: {path.name}")

    for path, exc in failed:
        print(f"Kept (could not read) {path.name}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
