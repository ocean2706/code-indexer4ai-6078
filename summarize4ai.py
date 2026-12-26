#!/usr/bin/env python3
"""summarize4ai — Summarize DuckDB KBs in duck4ai/ into 3-layer Markdown hierarchies for deterministic Q&A / RAG."""

import argparse
from pathlib import Path

import duckdb


def summarize_db(db_path: Path, out_root: Path, max_l3: int = 50):
    db_name = db_path.stem
    base = out_root / db_name
    l2_dir = base / "layer2_modules"
    l3_dir = base / "layer3_details"
    l2_dir.mkdir(parents=True, exist_ok=True)
    l3_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(db_path), read_only=True)
    tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]

    # Layer 1: Overview
    l1_lines = [f"# {db_name} — Layer 1 Overview\n", "| Table | Rows |", "| :--- | ---: |"]
    for t in tables:
        cnt = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        l1_lines.append(f"| `{t}` | {cnt} |")
    (base / "layer1_overview.md").write_text("\n".join(l1_lines) + "\n", encoding="utf-8")

    # Layer 2 & Layer 3 by schema type
    if "files" in tables and "c_functions" in tables:
        groups = con.execute("SELECT top_dir, COUNT(*) FROM files GROUP BY top_dir ORDER BY 2 DESC").fetchall()
        for top_dir, fcnt in groups[:30]:
            safe = top_dir.replace("/", "_")
            funcs = con.execute(
                "SELECT f.path, fn.name, fn.signature, fn.start_line, fn.end_line "
                "FROM c_functions fn JOIN files f ON fn.path = f.path WHERE f.top_dir = ? LIMIT 100",
                (top_dir,),
            ).fetchall()
            l2 = [f"# Module: {top_dir} ({fcnt} files)\n", "| File | Function | Lines |", "| :--- | :--- | :--- |"]
            for p, name, sig, s, e in funcs:
                l2.append(f"| `{p}` | `{name}` | {s}-{e} |")
            (l2_dir / f"{safe}.md").write_text("\n".join(l2) + "\n", encoding="utf-8")

            sub = l3_dir / safe
            sub.mkdir(parents=True, exist_ok=True)
            for p, name, sig, s, e in funcs[:max_l3]:
                fname = f"{name}.md".replace("/", "_")
                (sub / fname).write_text(
                    f"# `{name}`\n- **File:** `{p}` (L{s}-L{e})\n- **Signature:** `{sig}`\n",
                    encoding="utf-8",
                )

    elif "packages" in tables:
        groups = con.execute("SELECT LEFT(name, 1) AS ch, COUNT(*) FROM packages GROUP BY 1 ORDER BY 1").fetchall()
        for ch, pcnt in groups:
            safe = ch if ch.isalnum() else "other"
            pkgs = con.execute(
                "SELECT name, version, arch, summary, depends FROM packages WHERE LEFT(name, 1) = ? LIMIT 200",
                (ch,),
            ).fetchall()
            l2 = [f"# Packages '{safe}' ({pcnt} total)\n", "| Package | Version | Arch | Summary |", "| :--- | :--- | :--- | :--- |"]
            for name, ver, arch, summ, _ in pkgs:
                l2.append(f"| `{name}` | {ver} | {arch} | {(summ or '')[:100].replace('|', ' ')} |")
            (l2_dir / f"pkg_{safe}.md").write_text("\n".join(l2) + "\n", encoding="utf-8")

            sub = l3_dir / f"pkg_{safe}"
            sub.mkdir(parents=True, exist_ok=True)
            for name, ver, arch, summ, deps in pkgs[:max_l3]:
                (sub / f"{name}.md".replace("/", "_")).write_text(
                    f"# `{name}`\n- **Version:** {ver} ({arch})\n- **Summary:** {summ}\n- **Depends:** {deps}\n",
                    encoding="utf-8",
                )

    elif "man_pages" in tables:
        secs = con.execute("SELECT section, COUNT(*) FROM man_pages GROUP BY section ORDER BY section").fetchall()
        for sec, mcnt in secs:
            safe = f"sec_{sec}".replace("/", "_")
            pages = con.execute(
                "SELECT name, package, path FROM man_pages WHERE section = ? LIMIT 200",
                (sec,),
            ).fetchall()
            l2 = [f"# Man Section {sec} ({mcnt} pages)\n", "| Name | Package | Path |", "| :--- | :--- | :--- |"]
            for name, pkg, path in pages:
                l2.append(f"| `{name}` | {pkg} | `{path}` |")
            (l2_dir / f"{safe}.md").write_text("\n".join(l2) + "\n", encoding="utf-8")

    con.close()
    print(f"Summarized {db_name} -> {base}")


def main():
    ap = argparse.ArgumentParser(description="Generate 3-layer Markdown summaries from duck4ai/*.duckdb.")
    ap.add_argument("--duck-dir", default="duck4ai", help="Directory containing .duckdb files")
    ap.add_argument("--out-dir", default="duck4ai/summaries", help="Output directory for 3-layer Markdown")
    ap.add_argument("--max-l3", type=int, default=25, help="Max Layer 3 detail files per group")
    args = ap.parse_args()

    duck_dir = Path(args.duck_dir).resolve()
    out_root = Path(args.out_dir).resolve()
    for db in sorted(duck_dir.glob("*.duckdb")):
        summarize_db(db, out_root, max_l3=args.max_l3)


if __name__ == "__main__":
    main()
