#!/usr/bin/env python3
"""chat4ai — 100% Local LUIS + DuckDB FTS (BM25) + FlashRank Q&A over duck4ai/."""

import argparse
import pickle
import re
from pathlib import Path

import duckdb
from flashrank import Ranker, RerankRequest

DUCK_DIR = Path("duck4ai")
DATA_DIR = DUCK_DIR / "additional-ai-data"

with (DUCK_DIR / "luis_model.pkl").open("rb") as f:
    LUIS = pickle.load(f)
RANKER = Ranker(cache_dir=str(DATA_DIR / "flashrank"))


def fts_search(query: str, top_k: int = 3) -> str:
    passages = []
    if (DUCK_DIR / "reference_kb.duckdb").exists():
        con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"), read_only=True)
        con.execute("LOAD fts;")
        rows = con.execute(
            "SELECT platform, name, content, fts_main_tldr_pages.match_bm25(row_id, ?) AS score "
            "FROM tldr_pages WHERE score IS NOT NULL ORDER BY score DESC LIMIT 15",
            (query,),
        ).fetchall()
        con.close()
        for idx, (plat, name, content, _) in enumerate(rows):
            passages.append({"id": idx, "text": content, "meta": {"src": f"tldr:{plat}/{name}"}})

    if not passages:
        return "No FTS matches found."

    reranked = [r for r in RANKER.rerank(RerankRequest(query=query, passages=passages)) if r["score"] >= 0.45][:top_k]
    if not reranked:
        reranked = RANKER.rerank(RerankRequest(query=query, passages=passages))[:top_k]

    q_tokens = set(re.findall(r"[a-z0-9_]+", query.lower())) - {"how", "to", "in", "a", "the", "os", "do", "i"}
    results = []
    for item in reranked:
        lines = item["text"].splitlines()
        matched = [
            f"{lines[j]}\n{next((lines[k] for k in range(j+1, min(len(lines), j+4)) if lines[k].strip()), '')}".strip()
            for j, l in enumerate(lines)
            if any(t in l.lower() for t in q_tokens)
        ]
        snippet = "\n".join(matched[:3]) if matched else "\n".join(lines[:6])
        results.append(f"[{item['meta']['src']} | rerank={item['score']:.2f}]\n{snippet}")
    return "\n\n".join(results)


def answer_query(query: str) -> str:
    intent = LUIS["clf"].predict(LUIS["vec"].transform([query.lower()]))[0]
    q = query.lower()

    if intent == "pkg_diff":
        dbs = [(p.name.split(".")[0].replace("-linux", ""), p) for p in sorted(DUCK_DIR.glob("*.pkginfo.duckdb"))]
        matched = [p for k, p in dbs if k in q]
        if len(matched) >= 2:
            m_not = re.search(r"not in\s+([a-z0-9_-]+)", q)
            excl_name = m_not.group(1) if m_not else ""
            excl_db = next((p for k, p in dbs if excl_name and excl_name in k), matched[0])
            incl_db = next((p for p in matched if p != excl_db), matched[1])
            con = duckdb.connect(":memory:")
            con.execute(f"ATTACH '{incl_db}' AS inc (READ_ONLY)")
            con.execute(f"ATTACH '{excl_db}' AS exc (READ_ONLY)")
            rows = con.execute(
                "SELECT i.name, i.version, i.summary FROM inc.packages i "
                "LEFT JOIN exc.packages e ON i.name = e.name WHERE e.name IS NULL ORDER BY i.name"
            ).fetchall()
            con.close()
            preview = "\n".join(f"  - {n} ({v}): {(s or '')[:80]}" for n, v, s in rows[:15])
            return f"[LUIS: pkg_diff | {incl_db.stem} vs {excl_db.stem}] {len(rows)} packages:\n{preview}"

    if intent == "error_lookup":
        m = re.search(r"(\d+)", q)
        if m:
            con = duckdb.connect(str(DATA_DIR / "error_codes.duckdb"), read_only=True)
            rows = con.execute("SELECT domain, code, name, description FROM error_codes WHERE code = ?", (int(m.group(1)),)).fetchall()
            con.close()
            if rows:
                return "[LUIS: error_lookup]\n" + "\n".join(f"[{d}] {c} ({n}): {desc}" for d, c, n, desc in rows)

    if intent == "port_lookup":
        m = re.search(r"(\d+)", q)
        if m:
            con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"), read_only=True)
            rows = con.execute("SELECT service, port, protocol, description FROM iana_ports WHERE port = ? LIMIT 10", (m.group(1),)).fetchall()
            con.close()
            if rows:
                return "[LUIS: port_lookup]\n" + "\n".join(f"{svc} ({pt}/{proto}): {desc}" for svc, pt, proto, desc in rows)

    return f"[LUIS: {intent} | DuckDB FTS]\n" + fts_search(query)


def main():
    ap = argparse.ArgumentParser(description="chat4ai: 100% Local LUIS + DuckDB FTS Q&A.")
    ap.add_argument("query", nargs="*", help="Question to ask")
    args = ap.parse_args()
    if args.query:
        print(answer_query(" ".join(args.query)))
        return
    print("chat4ai (DuckDB FTS + LUIS + FlashRank). Type 'exit' to quit.")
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
