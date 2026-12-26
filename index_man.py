#!/usr/bin/env python3
"""Index all Fedora installed RPM man pages into a single DuckDB database for AI use."""

import argparse
import os
import re
import subprocess
from pathlib import Path

import duckdb

MAN_RE = re.compile(r"^/usr/share/man/man([0-9][^/]*)/([^/]+?)\.([0-9][^./]*)(?:\.gz|\.xz|\.bz2)?$")


def list_rpm_man_pages() -> list[tuple[str, str, str, str]]:
    """Return (package, section, name, path) for all man pages in installed RPMs."""
    out = subprocess.check_output(
        ["rpm", "-qa", "--qf", "[%{=NAME}\\t%{FILENAMES}\\n]"],
        text=True,
        errors="replace",
    )
    pages = []
    seen = set()
    for line in out.splitlines():
        if "\t" not in line:
            continue
        pkg, path = line.split("\t", 1)
        m = MAN_RE.match(path)
        if m and path not in seen and os.path.exists(path):
            seen.add(path)
            sec, name, _ = m.groups()
            pages.append((pkg, sec, name, path))
    return pages


def render_man_page(path: str) -> str:
    env = {**os.environ, "MANWIDTH": "100", "LANG": "C.UTF-8", "MAN_KEEP_FORMATTING": "0"}
    p = subprocess.run(
        ["man", "-l", path],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        timeout=10,
    )
    if p.returncode != 0 or not p.stdout:
        return ""
    col = subprocess.run(
        ["col", "-b"],
        input=p.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=5,
    )
    return col.stdout.decode("utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description="Index Fedora RPM man pages into DuckDB.")
    ap.add_argument("--out", default="man-kb-ai/man_kb.duckdb", help="Output DuckDB path")
    ap.add_argument("--limit", type=int, default=0, help="Optional limit for testing (0 = all)")
    args = ap.parse_args()

    out_db = Path(args.out).resolve()
    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    pages = list_rpm_man_pages()
    if args.limit > 0:
        pages = pages[: args.limit]

    con = duckdb.connect(str(out_db))
    con.execute(
        "CREATE TABLE man_pages (package VARCHAR, section VARCHAR, name VARCHAR, path VARCHAR, content VARCHAR, size_bytes BIGINT)"
    )

    rows = []
    for i, (pkg, sec, name, path) in enumerate(pages, 1):
        try:
            text = render_man_page(path)
        except Exception:
            text = ""
        rows.append((pkg, sec, name, path, text, len(text.encode("utf-8"))))
        if len(rows) >= 500:
            con.executemany("INSERT INTO man_pages VALUES (?, ?, ?, ?, ?, ?)", rows)
            rows.clear()
            print(f"Indexed {i}/{len(pages)}...", flush=True)

    if rows:
        con.executemany("INSERT INTO man_pages VALUES (?, ?, ?, ?, ?, ?)", rows)

    con.close()
    print(f"Done: indexed {len(pages)} man pages -> {out_db}")


if __name__ == "__main__":
    main()
