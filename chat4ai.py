#!/usr/bin/env python3
"""chat4ai — True LUIS (Intent+Entity NLU) + QnA Maker (TF-IDF/BM25) over duck4ai/."""

import argparse
import json
import re
from pathlib import Path

import duckdb
from rapidfuzz import process
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.svm import LinearSVC

DUCK_DIR = Path("duck4ai")
DATA_DIR = DUCK_DIR / "additional-ai-data"

INTENT_TRAINING = [
    ("what packages are not in debian and are in kali linux", "pkg_diff"),
    ("compare packages between kali and debian", "pkg_diff"),
    ("which packages are missing from debian", "pkg_diff"),
    ("what parameters does ls have", "man_lookup"),
    ("show man page for tar", "man_lookup"),
    ("what options and flags does grep support", "man_lookup"),
    ("what is error 519", "error_lookup"),
    ("meaning of errno 22", "error_lookup"),
    ("what does http status 403 mean", "error_lookup"),
    ("what service uses port 443", "port_lookup"),
    ("which protocol is on port 22", "port_lookup"),
    ("explain ventoy_get_disk_guid", "qna_search"),
    ("how does guacamole protocol work", "qna_search"),
    ("summarize grub2_kb", "qna_search"),
    ("what is bash", "define_lookup"),
    ("what is tar", "define_lookup"),
    ("what is nginx", "define_lookup"),
]


class LuisNLU:
    def __init__(self):
        texts = [t for t, _ in INTENT_TRAINING]
        labels = [y for _, y in INTENT_TRAINING]
        self.vec = TfidfVectorizer(ngram_range=(1, 2))
        X = self.vec.fit_transform(texts)
        self.clf = LinearSVC()
        self.clf.fit(X, labels)

    def predict(self, query: str) -> str:
        return self.clf.predict(self.vec.transform([query.lower()]))[0]


class QnAEngine:
    def __init__(self):
        self.docs: list[str] = []
        self.sources: list[str] = []
        for p in (DUCK_DIR / "summaries").rglob("*.md"):
            self.docs.append(p.read_text(encoding="utf-8", errors="replace"))
            self.sources.append(str(p.relative_to(DUCK_DIR)))
        self.vec = TfidfVectorizer(stop_words="english", max_features=20000)
        self.matrix = self.vec.fit_transform(self.docs) if self.docs else None

    def query(self, text: str, top_k: int = 3) -> str:
        if self.matrix is None:
            return "No QnA summaries indexed."
        q_vec = self.vec.transform([text])
        sims = cosine_similarity(q_vec, self.matrix).flatten()
        top_idx = sims.argsort()[::-1][:top_k]
        hits = [(sims[i], self.sources[i], self.docs[i]) for i in top_idx if sims[i] > 0.05]
        if not hits:
            return "No confident QnA match found."
        return "\n".join(
            f"[{src} | score={score:.2f}]\n" + "\n".join(doc.splitlines()[:6])
            for score, src, doc in hits
        )


NLU = LuisNLU()
QNA = QnAEngine()


def answer_query(query: str) -> str:
    intent = NLU.predict(query)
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

    if intent == "man_lookup" and (DUCK_DIR / "man_kb.duckdb").exists():
        tokens = [t for t in re.findall(r"[a-z0-9._-]+", q) if t not in {"what", "parameters", "does", "have", "man", "page", "for", "options", "flags", "show", "support"}]
        if tokens:
            con = duckdb.connect(str(DUCK_DIR / "man_kb.duckdb"), read_only=True)
            names = [r[0] for r in con.execute("SELECT DISTINCT name FROM man_pages WHERE section IN ('1','8')").fetchall()]
            best = process.extractOne(tokens[-1], names)
            if best and best[1] >= 80:
                row = con.execute("SELECT name, section, package, content FROM man_pages WHERE name = ? LIMIT 1", (best[0],)).fetchone()
                con.close()
                if row:
                    clean = re.sub(r"\x1b\[[0-9;]*m|\x1b\]8;;[^\x1b]*\x1b\\|[0-9]+m|8;;[^ ]*", "", row[3] or "")
                    opts = [l.strip() for l in clean.splitlines() if re.match(r"^\s*-[A-Za-z0-9-]", l)]
                    name_m = re.search(r"(?m)^NAME\s*\n\s*(.+)", clean)
                    summary = name_m.group(1).strip() if name_m else row[0]
                    return (
                        f"[LUIS: man_lookup | {row[0]}({row[1]}) | {row[2]}]\n"
                        f"Summary: {summary}\n"
                        f"Options ({len(opts)} found, first 15):\n" + "\n".join(f"  {o}" for o in opts[:15])
                    )
            con.close()

    if intent == "error_lookup":
        m = re.search(r"(\d+)", q)
        if m:
            con = duckdb.connect(str(DATA_DIR / "error_codes.duckdb"), read_only=True)
            rows = con.execute("SELECT domain, code, name, description FROM error_codes WHERE code = ?", (int(m.group(1)),)).fetchall()
            con.close()
            if rows:
                return f"[LUIS: error_lookup]\n" + "\n".join(f"[{d}] {c} ({n}): {desc}" for d, c, n, desc in rows)

    if intent == "port_lookup":
        m = re.search(r"(\d+)", q)
        if m:
            con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"), read_only=True)
            rows = con.execute("SELECT service, port, protocol, description FROM iana_ports WHERE port = ? LIMIT 10", (m.group(1),)).fetchall()
            con.close()
            if rows:
                return f"[LUIS: port_lookup]\n" + "\n".join(f"{svc} ({pt}/{proto}): {desc}" for svc, pt, proto, desc in rows)

    if intent == "define_lookup":
        tokens = [t for t in re.findall(r"[a-z0-9._-]+", q) if t not in {"what", "is", "are", "a", "an", "the"}]
        if tokens:
            term = tokens[-1]
            parts = [f"[LUIS: define_lookup | {term}]"]
            if (DUCK_DIR / "man_kb.duckdb").exists():
                con = duckdb.connect(str(DUCK_DIR / "man_kb.duckdb"), read_only=True)
                row = con.execute("SELECT name, section, package, content FROM man_pages WHERE name = ? AND section IN ('1','8') LIMIT 1", (term,)).fetchone()
                con.close()
                if row:
                    clean = re.sub(r"\x1b\[[0-9;]*m|\x1b\]8;;[^\x1b]*\x1b\\|[0-9]+m|8;;[^ ]*", "", row[3] or "")
                    m = re.search(r"(?m)^NAME\s*\n\s*(.+)", clean)
                    parts.append(f"Man ({row[0]}({row[1]}), {row[2]}): {m.group(1).strip() if m else row[0]}")
            for pkg_db in sorted(DUCK_DIR.glob("*.pkginfo.duckdb"))[:1]:
                con = duckdb.connect(str(pkg_db), read_only=True)
                prow = con.execute("SELECT name, version, summary FROM packages WHERE name = ? LIMIT 1", (term,)).fetchone()
                con.close()
                if prow:
                    parts.append(f"Package ({pkg_db.stem}): {prow[0]} {prow[1]} — {prow[2]}")
            if len(parts) > 1:
                return "\n".join(parts)

    # Code symbol / function lookup across *_kb.duckdb
    for tok in re.findall(r"[a-zA-Z0-9_]{3,}", query):
        if tok.lower() in {"explain", "what", "where", "how", "does", "work", "the", "and", "for"}:
            continue
        for db in sorted(DUCK_DIR.glob("*_kb.duckdb")):
            con = duckdb.connect(str(db), read_only=True)
            tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
            if "c_functions" in tables:
                rows = con.execute(
                    "SELECT path, name, signature, start_line, end_line FROM c_functions WHERE name ILIKE ? LIMIT 5",
                    (f"%{tok}%",),
                ).fetchall()
                if rows:
                    p, n, sig, s, e = rows[0]
                    callees = [
                        r[0]
                        for r in con.execute(
                            "SELECT DISTINCT callee_name FROM c_calls WHERE caller_path = ? AND caller_func = ? LIMIT 15",
                            (p, n),
                        ).fetchall()
                    ]
                    con.close()
                    return (
                        f"[LUIS: {intent} | {db.name}]\n"
                        f"Symbol:    {n}\n"
                        f"Location:  {p} (L{s}-L{e})\n"
                        f"Signature: {sig}\n"
                        f"Calls:     {', '.join(callees) or 'none'}"
                    )
            con.close()

    return f"[LUIS: {intent} -> QnA]\n" + QNA.query(query)


def main():
    ap = argparse.ArgumentParser(description="chat4ai: LUIS + QnA Maker over duck4ai/.")
    ap.add_argument("query", nargs="*", help="Question to ask")
    args = ap.parse_args()
    if args.query:
        print(answer_query(" ".join(args.query)))
        return
    print("chat4ai (LUIS + QnA). Type 'exit' to quit.")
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
