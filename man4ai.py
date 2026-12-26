#!/usr/bin/env python3
"""man4ai — Index all Fedora installed RPM man pages into DuckDB for AI/RAG."""

import argparse
from pathlib import Path

import duckdb

from extractors import list_rpm_man_pages, render_man_page


def main():
    ap = argparse.ArgumentParser(description="Index Fedora RPM man pages into DuckDB.")
    ap.add_argument("--out", default="duck4ai/man_kb.duckdb", help="Output DuckDB path")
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
