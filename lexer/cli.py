"""CLI entry point for code-indexer/lexer."""

from __future__ import annotations

import json
import typer

from .indexer import LexedIndexer
from .reasoning.analyzer import analyze_phrase
from .tokenizer import WordToTokenDictionary, tokenize_text

app = typer.Typer(help="Deterministic lexer, tokenizer, reasoner, and document indexer.")


@app.command()
def analyze(text: str, use_index: bool = typer.Option(False, "--use-index", help="Check indexed docs for context.")) -> None:
    """Analyze subject, predicate, intent, logical scope, and reason."""
    hits = []
    if use_index:
        idx = LexedIndexer()
        hits = idx.query(text, top_k=3)
    res = analyze_phrase(text, has_context=bool(hits))
    out = res.to_dict()
    if use_index and hits:
        out["summary"] = LexedIndexer().summarize_query(text, top_k=3)
    typer.echo(json.dumps(out, indent=2))


@app.command()
def tokenize(text: str) -> None:
    """Tokenize text and map words to token IDs."""
    vocab = WordToTokenDictionary()
    tokens = tokenize_text(text, vocab)
    vocab.save_generated()
    typer.echo(json.dumps([t.__dict__ for t in tokens], indent=2))


@app.command()
def index(path: str) -> None:
    """Index a document (.txt, .md, .pdf, .docx, .odt, .html, .xml, .xlsx, .csv)."""
    idx = LexedIndexer()
    info = idx.index_file(path)
    typer.echo(json.dumps(info, indent=2))


@app.command("index-dir")
def index_dir(
    directory: str,
    exts: str = typer.Option(".rst,.txt,.md", "--exts", help="Comma-separated file extensions to index."),
    limit: int = typer.Option(0, "--limit", help="Max files to index (0 = all)."),
) -> None:
    """Recursively index supported documents in a directory."""
    from pathlib import Path

    allowed = {e.strip().lower() for e in exts.split(",") if e.strip()}
    root = Path(directory)
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in allowed)
    if limit > 0:
        files = files[:limit]

    idx = LexedIndexer()
    total_chunks = 0
    total_tokens = 0
    for i, f in enumerate(files, 1):
        info = idx.index_file(f)
        total_chunks += info["chunks"]
        total_tokens += info["tokens"]
        if i % 200 == 0:
            typer.echo(f"Indexed {i}/{len(files)} files...")
    typer.echo(json.dumps({"files": len(files), "chunks": total_chunks, "tokens": total_tokens}, indent=2))


@app.command()
def ask(question: str, top_k: int = 3) -> None:
    """Deterministically summarize indexed documents for a question."""
    idx = LexedIndexer()
    typer.echo(idx.summarize_query(question, top_k=top_k))


@app.command()
def clarify(question: str, choose_id: str = typer.Option("", "--choose", help="Sentence ID chosen by user."), note: str = typer.Option("", "--note", help="Clarification note.")) -> None:
    """Propose similar cataloged sentences for clarification, or record user's choice."""
    idx = LexedIndexer()
    if choose_id:
        row = idx.conn.execute("SELECT text FROM sentences WHERE sentence_id = ?", [choose_id]).fetchone()
        ans = row[0] if row else choose_id
        idx.remember_qa(question, choose_id, ans, note or "user_clarified")
        typer.echo(json.dumps({"status": "remembered", "chosen_sentence_id": choose_id, "note": note or "user_clarified"}, indent=2))
        return
    proposals = idx.propose_clarifications(question)
    typer.echo(json.dumps({"question": question, "proposals": proposals}, indent=2))


@app.command("generate-questions")
def generate_questions(limit: int = typer.Option(10, "--limit", help="Max questions to generate."), doc_id: str = typer.Option("", "--doc", help="Optional doc_id filter.")) -> None:
    """Generate and store deterministic questions from cataloged sentences."""
    idx = LexedIndexer()
    results = idx.generate_questions(limit=limit, doc_id=doc_id or None)
    typer.echo(json.dumps(results, indent=2))


if __name__ == "__main__":
    app()
