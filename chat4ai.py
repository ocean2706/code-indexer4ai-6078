#!/usr/bin/env python3
"""chat4ai — Deterministic Q&A / LUIS-like chat over duck4ai/ summaries and DuckDB KBs."""

import argparse
import re
from pathlib import Path

import duckdb

DUCK_DIR = Path("duck4ai")


def resolve_pkg_db(query: str) -> list[tuple[str, Path]]:
    q = query.lower()
    dbs = []
    for p in sorted(DUCK_DIR.glob("*.pkginfo.duckdb")):
        key = p.name.split(".")[0].replace("-linux", "")
        if key in q:
            dbs.append((key, p))
    return dbs


def answer_query(query: str) -> str:
    q = query.lower().strip()

    # 1. Package diff intent: "not in X and are in Y" / "in Y but not in X"
    if "package" in q and ("not in" in q or "diff" in q or "missing" in q):
        dbs = resolve_pkg_db(q)
        if len(dbs) >= 2:
            # Determine which DB is excluded ("not in <name>")
            m_not = re.search(r"not in\s+([a-z0-9_-]+)", q)
            excl_name = m_not.group(1) if m_not else dbs[0][0]
            excl_db = next((p for k, p in dbs if excl_name in k), dbs[0][1])
            incl_db = next((p for k, p in dbs if p != excl_db), dbs[1][1])

            con = duckdb.connect(":memory:")
            con.execute(f"ATTACH '{incl_db}' AS inc (READ_ONLY)")
            con.execute(f"ATTACH '{excl_db}' AS exc (READ_ONLY)")
            rows = con.execute(
                "SELECT i.name, i.version, i.summary FROM inc.packages i "
                "LEFT JOIN exc.packages e ON i.name = e.name "
                "WHERE e.name IS NULL ORDER BY i.name"
            ).fetchall()
            con.close()
            preview = "\n".join(f"  - {n} ({v}): {(s or '')[:80]}" for n, v, s in rows[:20])
            return (
                f"[Source: {incl_db.name} vs {excl_db.name}]\n"
                f"Found {len(rows)} packages in {incl_db.stem} not in {excl_db.stem}. First 20:\n{preview}"
            )

    # 2. Error code intent
    m_err = re.search(r"(?:error|errno|code)\s+(\d+)", q)
    if m_err:
        code = int(m_err.group(1))
        con = duckdb.connect(str(DUCK_DIR / "additional-ai-data/error_codes.duckdb"), read_only=True)
        rows = con.execute("SELECT domain, code, name, description FROM error_codes WHERE code = ?", (code,)).fetchall()
        con.close()
        if rows:
            return "\n".join(f"[{d}] {c} ({n}): {desc}" for d, c, n, desc in rows)

    # 3. Port lookup intent
    m_port = re.search(r"port\s+(\d+)", q)
    if m_port:
        port = m_port.group(1)
        con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"), read_only=True)
        rows = con.execute("SELECT service, port, protocol, description FROM iana_ports WHERE port = ? LIMIT 10", (port,)).fetchall()
        con.close()
        if rows:
            return "\n".join(f"{svc} ({pt}/{proto}): {desc}" for svc, pt, proto, desc in rows)

    # 4. Man-page / command parameters intent
    m_man = re.search(r"(?:parameters|options|flags|man)\s+(?:for|of|does\s+)?([a-z0-9._-]+)", q) or re.search(
        r"([a-z0-9._-]+)\s+(?:have|parameters|options|flags)", q
    )
    if m_man and (DUCK_DIR / "man_kb.duckdb").exists():
        cmd = m_man.group(1)
        if cmd not in ("what", "which", "does", "do", "have"):
            con = duckdb.connect(str(DUCK_DIR / "man_kb.duckdb"), read_only=True)
            row = con.execute(
                "SELECT name, section, package, content FROM man_pages WHERE name = ? AND section IN ('1', '8') LIMIT 1",
                (cmd,),
            ).fetchone()
            con.close()
            if row:
                lines = [l for l in (row[3] or "").splitlines() if l.strip()][:30]
                return f"[Source: man_kb.duckdb — {row[0]}({row[1]}) from {row[2]}]\n" + "\n".join(lines)

    return search_summaries(query)


def search_summaries(query: str, top_k: int = 5) -> str:
    from rank_bm25 import BM25Okapi

    sum_dir = DUCK_DIR / "summaries"
    docs, paths = [], []
    for p in sum_dir.rglob("*.md"):
        text = p.read_text(encoding="utf-8", errors="replace")
        docs.append(re.findall(r"[a-z0-9_]+", text.lower()))
        paths.append(p)
    if not docs:
        return "No summaries found in duck4ai/summaries/."

    bm25 = BM25Okapi(docs)
    tokens = re.findall(r"[a-z0-9_]+", query.lower())
    scores = bm25.get_scores(tokens)
    ranked = sorted(zip(scores, paths), key=lambda x: x[0], reverse=True)[:top_k]
    hits = [(s, p) for s, p in ranked if s > 0]
    if not hits:
        return "No matching summaries found."

    out = ["[Source: duck4ai/summaries/ (BM25)]"]
    for score, p in hits:
        snippet = "\n  ".join(p.read_text(encoding="utf-8", errors="replace").splitlines()[:6])
        out.append(f"- **{p.relative_to(DUCK_DIR)}** (score={score:.2f})\n  {snippet}")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Deterministic Q&A chat over duck4ai/.")
    ap.add_argument("query", nargs="*", help="Question to ask (omit for interactive mode)")
    args = ap.parse_args()

    if args.query:
        print(answer_query(" ".join(args.query)))
        return

    print("chat4ai (deterministic Q&A). Type 'exit' to quit.")
    while True:
        try:
            q = input("> ").strip()
        except EOFError:
            break
        if not q or q.lower() in ("exit", "quit"):
            break
        print(answer_query(q))


if __name__ == "__main__":
    main()
