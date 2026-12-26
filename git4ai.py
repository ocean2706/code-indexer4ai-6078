#!/usr/bin/env python3
"""git4ai — Index git commit history across repositories into DuckDB."""

import argparse
import subprocess
from pathlib import Path

import duckdb


def main():
    ap = argparse.ArgumentParser(description="Index git commit history into DuckDB.")
    ap.add_argument("--root", default=".", help="Workspace root containing git repos")
    ap.add_argument("--out", default="duck4ai/git_history.duckdb", help="Output DuckDB path")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    out_db = Path(args.out).resolve()
    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    rows = []
    for git_dir in sorted(root.glob("*/.git")):
        repo = git_dir.parent
        out = subprocess.check_output(
            ["git", "-C", str(repo), "log", "-n", "200", "--pretty=format:%H\t%an\t%aI\t%s"],
            text=True,
            errors="replace",
        )
        for line in out.splitlines():
            parts = line.split("\t", 3)
            if len(parts) == 4:
                rows.append((repo.name, parts[0], parts[1], parts[2], parts[3]))

    con = duckdb.connect(str(out_db))
    con.execute("CREATE TABLE commits (repo VARCHAR, hash VARCHAR, author VARCHAR, date VARCHAR, message VARCHAR)")
    con.executemany("INSERT INTO commits VALUES (?, ?, ?, ?, ?)", rows)
    con.close()
    print(f"Indexed {len(rows)} commits -> {out_db}")


if __name__ == "__main__":
    main()
