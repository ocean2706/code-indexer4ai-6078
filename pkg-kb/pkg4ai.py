#!/usr/bin/env python3
"""pkg4ai — Unified RPM & APT/Debian package metadata + dependencies scraper into DuckDB."""

import argparse
import gzip
import lzma
import shutil
import subprocess
import urllib.request
from pathlib import Path

import duckdb


def scrape_rpm() -> list[tuple[str, str, str, str, str, str, str, str]]:
    out = subprocess.check_output(
        ["rpm", "-qa", "--qf", "%{NAME}\t%{VERSION}-%{RELEASE}\t%{ARCH}\t%{SUMMARY}\t%{LICENSE}\t%{URL}\t[%{REQUIRENAME},]\n"],
        text=True,
        errors="replace",
    )
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 7:
            rows.append(("rpm", parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], parts[6].rstrip(",")))
    return rows


def scrape_apt() -> list[tuple[str, str, str, str, str, str, str, str]]:
    out = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Architecture}\t${binary:Summary}\t${Homepage}\t${Depends}\n"],
        text=True,
        errors="replace",
    )
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 6:
            rows.append(("apt", parts[0], parts[1], parts[2], parts[3], "", parts[4], parts[5]))
    return rows


def scrape_apt_url(url: str, distro_label: str) -> list[tuple[str, str, str, str, str, str, str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "pkg4ai/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    if url.endswith(".gz"):
        text = gzip.decompress(raw).decode("utf-8", errors="replace")
    elif url.endswith(".xz"):
        text = lzma.decompress(raw).decode("utf-8", errors="replace")
    else:
        text = raw.decode("utf-8", errors="replace")

    rows = []
    for stanza in text.strip().split("\n\n"):
        meta: dict[str, str] = {}
        for line in stanza.splitlines():
            if ": " in line and not line.startswith(" "):
                k, v = line.split(": ", 1)
                meta[k] = v.strip()
        if "Package" in meta:
            rows.append((
                distro_label,
                meta.get("Package", ""),
                meta.get("Version", ""),
                meta.get("Architecture", ""),
                meta.get("Description", ""),
                "",
                meta.get("Homepage", ""),
                meta.get("Depends", ""),
            ))
    return rows


def main():
    ap = argparse.ArgumentParser(description="Scrape RPM/APT package metadata & dependencies into DuckDB.")
    ap.add_argument("--out", default="duck4ai/pkg_kb.duckdb", help="Output DuckDB path")
    ap.add_argument("--apt-url", help="Remote APT Packages(.gz/.xz) URL")
    ap.add_argument("--distro", default="apt", help="Distro family/label when using --apt-url")
    args = ap.parse_args()

    out_db = Path(args.out).resolve()
    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    rows = []
    if args.apt_url:
        rows.extend(scrape_apt_url(args.apt_url, args.distro))
    else:
        if shutil.which("rpm"):
            rows.extend(scrape_rpm())
        if shutil.which("dpkg-query"):
            rows.extend(scrape_apt())

    con = duckdb.connect(str(out_db))
    con.execute(
        "CREATE TABLE packages (distro_family VARCHAR, name VARCHAR, version VARCHAR, arch VARCHAR, summary VARCHAR, license VARCHAR, url VARCHAR, depends VARCHAR)"
    )
    con.executemany("INSERT INTO packages VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.close()
    print(f"Indexed {len(rows)} packages -> {out_db}")


if __name__ == "__main__":
    main()
