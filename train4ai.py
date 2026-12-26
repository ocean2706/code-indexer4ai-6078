#!/usr/bin/env python3
"""train4ai — Build trained TF-IDF + LSA (TruncatedSVD) vector index, BM25, and LUIS intent model."""

import pickle
import re
import shutil
from pathlib import Path

import duckdb
import tantivy
from rank_bm25 import BM25Okapi
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from sklearn.svm import LinearSVC

DUCK_DIR = Path("duck4ai")
DATA_DIR = DUCK_DIR / "additional-ai-data"

INTENT_DATA = [
    ("what packages are not in debian and are in kali linux", "pkg_diff"),
    ("compare packages between kali and debian", "pkg_diff"),
    ("what is error 519", "error_lookup"),
    ("meaning of errno 22", "error_lookup"),
    ("what service uses port 443", "port_lookup"),
    ("which protocol is on port 22", "port_lookup"),
    ("how do i list hidden files in a directory", "vector_qna"),
    ("explain ventoy_get_disk_guid", "vector_qna"),
    ("what is bash", "vector_qna"),
    ("what parameters does ls have", "vector_qna"),
]


def clean_text(s: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m|\x1b\]8;;[^\x1b]*\x1b\\|[0-9]+m|8;;[^ ]*", "", s or "")


def collect_corpus() -> list[tuple[str, str]]:
    docs: list[tuple[str, str]] = []

    if (DUCK_DIR / "reference_kb.duckdb").exists():
        con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"), read_only=True)
        for plat, name, content in con.execute("SELECT platform, name, content FROM tldr_pages").fetchall():
            docs.append((f"tldr:{plat}/{name}", f"{name} ({plat}): {clean_text(content)[:800]}"))
        con.close()

    if (DUCK_DIR / "man_kb.duckdb").exists():
        con = duckdb.connect(str(DUCK_DIR / "man_kb.duckdb"), read_only=True)
        for name, sec, pkg, content in con.execute(
            "SELECT name, section, package, content FROM man_pages WHERE section IN ('1','8')"
        ).fetchall():
            docs.append((f"man:{name}({sec}) [{pkg}]", clean_text(content)[:3000]))
        con.close()

    for db in sorted(DUCK_DIR.glob("*_kb.duckdb")):
        con = duckdb.connect(str(db), read_only=True)
        tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        if "files" in tables:
            dirs: dict[str, set[str]] = {}
            for (p,) in con.execute("SELECT path FROM files").fetchall():
                parts = p.split("/")
                if len(parts) >= 3:
                    parent = "/".join(parts[:2])
                    dirs.setdefault(parent, set()).add(parts[2])
            for parent, subs in dirs.items():
                docs.append((f"dir:{db.stem}:{parent}", f"Directory {parent} subdirectories: {', '.join(sorted(subs)[:40])}"))
        if "c_functions" in tables:
            for p, name, sig, s, e in con.execute("SELECT path, name, signature, start_line, end_line FROM c_functions").fetchall():
                docs.append((f"code:{db.stem}:{name} ({p}:L{s}-L{e})", f"{name} {sig} {p}"))
        if "c_types" in tables:
            for p, kind, name, s, e in con.execute("SELECT path, kind, name, start_line, end_line FROM c_types").fetchall():
                docs.append((f"type:{db.stem}:{name} ({p}:L{s}-L{e})", f"{kind} {name} in {p}"))
        con.close()

    if (DUCK_DIR / "git_history.duckdb").exists():
        con = duckdb.connect(str(DUCK_DIR / "git_history.duckdb"), read_only=True)
        for repo, h, date, msg in con.execute("SELECT repo, hash, date, message FROM commits").fetchall():
            docs.append((f"git:{repo}:{h[:7]}", f"{repo} commit {date}: {msg}"))
        con.close()

    return docs


def main():
    print("Collecting corpus from duck4ai/...")
    corpus = collect_corpus()
    sources = [s for s, _ in corpus]
    texts = [t for _, t in corpus]
    print(f"Loaded {len(texts)} documents. Training TF-IDF + LSA vectors + BM25...")

    vec = TfidfVectorizer(stop_words="english", max_features=30000, ngram_range=(1, 2))
    tfidf = vec.fit_transform(texts)
    svd = TruncatedSVD(n_components=128, random_state=42)
    dense = normalize(svd.fit_transform(tfidf))

    tokenized = [re.findall(r"[a-z0-9_]+", t.lower()) for t in texts]
    bm25 = BM25Okapi(tokenized)

    with (DUCK_DIR / "ai_index.pkl").open("wb") as f:
        pickle.dump({"sources": sources, "texts": texts, "vec": vec, "svd": svd, "dense": dense, "bm25": bm25}, f)

    luis_vec = TfidfVectorizer(ngram_range=(1, 2))
    X = luis_vec.fit_transform([t for t, _ in INTENT_DATA])
    clf = LinearSVC().fit(X, [y for _, y in INTENT_DATA])
    with (DUCK_DIR / "luis_model.pkl").open("wb") as f:
        pickle.dump({"vec": luis_vec, "clf": clf}, f)

    # Build local Tantivy full-text index
    t_dir = DUCK_DIR / "tantivy_idx"
    if t_dir.exists():
        shutil.rmtree(t_dir)
    t_dir.mkdir(parents=True, exist_ok=True)
    schema = (
        tantivy.SchemaBuilder()
        .add_text_field("source", stored=True)
        .add_text_field("body", stored=True)
        .build()
    )
    t_idx = tantivy.Index(schema, path=str(t_dir))
    writer = t_idx.writer()
    for src, txt in corpus:
        writer.add_document(tantivy.Document(source=src, body=txt))
    writer.commit()

    print(f"Saved duck4ai/ai_index.pkl, duck4ai/luis_model.pkl, and duck4ai/tantivy_idx/ ({len(texts)} docs)")


if __name__ == "__main__":
    main()
