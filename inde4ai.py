#!/usr/bin/env python3
"""inde4ai — Modular codebase & documentation indexer into DuckDB for AI/RAG."""

import argparse
import os
from pathlib import Path

import duckdb

from extractors import BUILD_FILENAMES, extract_build_file, extract_c_file

EXT_CATEGORIES = {
    ".c": "c",
    ".h": "c",
    ".java": "java",
    ".js": "js",
    ".mjs": "js",
    ".ts": "ts",
    ".html": "web",
    ".css": "web",
    ".xml": "xml",
    ".sql": "sql",
    ".properties": "config",
    ".yml": "config",
    ".yaml": "config",
    ".json": "config",
    ".sh": "shell",
    ".bash": "shell",
    ".md": "doc",
    ".txt": "doc",
    ".cfg": "config",
    ".ini": "config",
    ".inf": "build",
    ".dsc": "build",
    ".mk": "build",
    ".s": "asm",
    ".asm": "asm",
}


def main():
    ap = argparse.ArgumentParser(description="Index source trees and docs into DuckDB for AI/RAG.")
    ap.add_argument("--src", nargs="+", required=True, help="Source root directories")
    ap.add_argument("--out", default="duck4ai/code_kb.duckdb", help="Output DuckDB path")
    args = ap.parse_args()

    out_db = Path(args.out).resolve()
    out_db.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    con = duckdb.connect(str(out_db))
    con.execute("CREATE TABLE files (path VARCHAR, top_dir VARCHAR, category VARCHAR, extension VARCHAR, size_bytes BIGINT, lines BIGINT)")
    con.execute("CREATE TABLE c_functions (path VARCHAR, name VARCHAR, signature VARCHAR, start_line INTEGER, end_line INTEGER)")
    con.execute("CREATE TABLE c_types (path VARCHAR, kind VARCHAR, name VARCHAR, start_line INTEGER, end_line INTEGER)")
    con.execute("CREATE TABLE c_calls (caller_path VARCHAR, caller_func VARCHAR, caller_line INTEGER, callee_name VARCHAR, call_line INTEGER)")
    con.execute("CREATE TABLE c_exports (path VARCHAR, export_type VARCHAR, symbol VARCHAR)")
    con.execute("CREATE TABLE build_deps (path VARCHAR, tool VARCHAR, kind VARCHAR, name VARCHAR)")

    file_rows, func_rows, type_rows, call_rows, build_rows = [], [], [], [], []
    for src_arg in args.src:
        src_root = Path(src_arg).resolve()
        if not src_root.exists():
            print(f"Warning: {src_root} does not exist, skipping.")
            continue
        base_root = src_root.parent
        for root, _, files in os.walk(src_root):
            for f in files:
                p = Path(root) / f
                ext = p.suffix.lower()
                category = EXT_CATEGORIES.get(ext) or ("build" if f in BUILD_FILENAMES or f == "Dockerfile" else None)
                if not category:
                    continue
                if f in BUILD_FILENAMES:
                    build_rows.extend(extract_build_file(base_root, p))
                if ext in (".c", ".h"):
                    rel, sz, lines, funcs, types, calls = extract_c_file(base_root, p)
                    func_rows.extend(funcs)
                    type_rows.extend(types)
                    call_rows.extend(calls)
                else:
                    rel = str(p.relative_to(base_root))
                    data = p.read_bytes()
                    sz, lines = len(data), data.count(b"\n")
                top = rel.split("/", 1)[0] if "/" in rel else "."
                file_rows.append((rel, top, category, ext, sz, lines))

    con.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)", file_rows)
    con.executemany("INSERT INTO c_functions VALUES (?, ?, ?, ?, ?)", func_rows)
    con.executemany("INSERT INTO c_types VALUES (?, ?, ?, ?, ?)", type_rows)
    con.executemany("INSERT INTO c_calls VALUES (?, ?, ?, ?, ?)", call_rows)
    con.executemany("INSERT INTO build_deps VALUES (?, ?, ?, ?)", build_rows)
    con.close()
    print(f"Indexed {len(file_rows)} files, {len(func_rows)} C functions, {len(type_rows)} C types, {len(call_rows)} C calls, {len(build_rows)} build deps -> {out_db}")


if __name__ == "__main__":
    main()
