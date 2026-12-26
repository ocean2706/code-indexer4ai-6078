#!/usr/bin/env python3
"""pkg4ai — Unified RPM & APT/Debian package metadata scraper into DuckDB."""

import argparse
import shutil
import subprocess
from pathlib import Path

import duckdb


def scrape_rpm() -> list[tuple[str, str, str, str, str, str, str]]:
    out = subprocess.check_output(
        ["rpm", "-qa", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{ARCH}\t%{SUMMARY}\t%{LICENSE}\t%{URL}\n"],
        text=True,
        errors="replace",
    )
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 6:
            rows.append(("rpm", parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]))
    return rows


def scrape_apt() -> list[tuple[str, str, str, str, str, str, str]]:
    out = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Architecture}\t${binary:Summary}\t${Homepage}\n"],
        text=True,
        errors="replace",
    )
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 5:
            rows.append(("apt", parts[0], parts[1], parts[2], parts[3], "", parts[4]))
    return rows


def main():
    ap = argparse.ArgumentParser(description="Scrape RPM/APT package metadata into a unified DuckDB.")
    ap.add_argument("--out", default="duck4ai/pkg_kb.duckdb", help="Output DuckDB path")
    args = ap.parse_args()

    out_db = Path(args.out).resolve()
    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    rows = []
    if shutil.which("rpm"):
        rows.extend(scrape_rpm())
    if shutil.which("dpkg-query"):
        rows.extend(scrape_apt())

    con = duckdb.connect(str(out_db))
    con.execute(
        "CREATE TABLE packages (distro_family VARCHAR, name VARCHAR, version VARCHAR, arch VARCHAR, summary VARCHAR, license VARCHAR, url VARCHAR)"
    )
    con.executemany("INSERT INTO packages VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    con.close()
    print(f"Indexed {len(rows)} packages -> {out_db}")


if __name__ == "__main__":
    main()
