#!/usr/bin/env python3
"""train4ai — Build DuckDB FTS indexes directly inside duck4ai/*.duckdb + LUIS intent model."""

import pickle
from pathlib import Path

import duckdb
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC

DUCK_DIR = Path("duck4ai")

INTENT_DATA = [
    ("what packages are not in debian and are in kali linux", "pkg_diff"),
    ("compare packages between kali and debian", "pkg_diff"),
    ("what is error 519", "error_lookup"),
    ("meaning of errno 22", "error_lookup"),
    ("what service uses port 443", "port_lookup"),
    ("which protocol is on port 22", "port_lookup"),
    ("how do i list hidden files in a directory", "fts_qna"),
    ("explain ventoy_get_disk_guid", "fts_qna"),
    ("what is bash", "fts_qna"),
    ("what parameters does ls have", "fts_qna"),
]


def add_fts(db_path: Path, table: str, id_col: str, *cols: str):
    con = duckdb.connect(str(db_path))
    con.execute("LOAD fts;")
    con.execute(f"PRAGMA drop_fts_index('{table}');" if False else "SELECT 1;")
    try:
        con.execute(f"PRAGMA create_fts_index('{table}', '{id_col}', {', '.join(repr(c) for c in cols)}, overwrite=1);")
        print(f"FTS indexed {db_path.name}:{table}")
    except Exception as e:
        print(f"FTS skip {db_path.name}:{table}: {e}")
    con.close()


def main():
    # Install/load fts once
    c = duckdb.connect(":memory:")
    c.execute("INSTALL fts; LOAD fts;")
    c.close()

    if (DUCK_DIR / "reference_kb.duckdb").exists():
        con = duckdb.connect(str(DUCK_DIR / "reference_kb.duckdb"))
        con.execute("ALTER TABLE tldr_pages ADD COLUMN IF NOT EXISTS row_id INTEGER;")
        con.execute("UPDATE tldr_pages SET row_id = rowid;")
        con.close()
        add_fts(DUCK_DIR / "reference_kb.duckdb", "tldr_pages", "row_id", "name", "platform", "content")

    luis_vec = TfidfVectorizer(ngram_range=(1, 2))
    X = luis_vec.fit_transform([t for t, _ in INTENT_DATA])
    clf = LinearSVC().fit(X, [y for _, y in INTENT_DATA])
    with (DUCK_DIR / "luis_model.pkl").open("wb") as f:
        pickle.dump({"vec": luis_vec, "clf": clf}, f)
    print("Saved duck4ai/luis_model.pkl")


if __name__ == "__main__":
    main()
