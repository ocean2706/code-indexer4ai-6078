"""Deterministic document indexer and extractive summarizer backed by DuckDB + BM25."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import duckdb
from rank_bm25 import BM25Okapi

from .readers import read_document
from .reasoning.analyzer import analyze_phrase
from .tokenizer import WordToTokenDictionary, tokenize_text, GENERATED_ASSETS_DIR

DEFAULT_DB_PATH = GENERATED_ASSETS_DIR / "lexed_index.duckdb"

_STOP_STEMS = {
    "what", "is", "are", "was", "were", "the", "a", "an", "in", "on",
    "to", "of", "for", "and", "or", "how", "whi", "who", "where", "when",
    "which", "do", "doe", "did", "be", "been", "be", "it", "this", "that",
}


def _chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Split text deterministically into overlapping character chunks aligned to lines."""
    lines = text.splitlines()
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for line in lines:
        if current_len + len(line) + 1 > chunk_size and current:
            chunks.append("\n".join(current))
            # Keep tail lines for overlap
            tail: list[str] = []
            tail_len = 0
            for prev in reversed(current):
                if tail_len + len(prev) + 1 <= overlap:
                    tail.insert(0, prev)
                    tail_len += len(prev) + 1
                else:
                    break
            current = tail
            current_len = tail_len
        current.append(line)
        current_len += len(line) + 1

    if current:
        chunks.append("\n".join(current))
    return chunks


class LexedIndexer:
    """Indexes documents into DuckDB and performs deterministic BM25 retrieval + summarization."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(str(self.db_path))
        self._init_schema()
        self.dictionary = WordToTokenDictionary()

    def _init_schema(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                doc_id VARCHAR PRIMARY KEY,
                source_path VARCHAR,
                sha256 VARCHAR,
                token_count INTEGER
            );
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id VARCHAR PRIMARY KEY,
                doc_id VARCHAR,
                chunk_index INTEGER,
                content VARCHAR,
                stems_json VARCHAR
            );
            CREATE TABLE IF NOT EXISTS sentences (
                sentence_id VARCHAR PRIMARY KEY,
                doc_id VARCHAR,
                chunk_id VARCHAR,
                text VARCHAR,
                subject VARCHAR,
                predicate VARCHAR,
                intent VARCHAR,
                logical_scope VARCHAR,
                token_ids_json VARCHAR
            );
            CREATE TABLE IF NOT EXISTS token_graph (
                src_token_id INTEGER,
                dst_token_id INTEGER,
                relation VARCHAR,
                weight INTEGER DEFAULT 1,
                PRIMARY KEY (src_token_id, dst_token_id, relation)
            );
            CREATE TABLE IF NOT EXISTS qa_memory (
                qa_id VARCHAR PRIMARY KEY,
                question VARCHAR,
                intent VARCHAR,
                subject VARCHAR,
                predicate VARCHAR,
                chosen_sentence_id VARCHAR,
                answer_text VARCHAR,
                clarification_note VARCHAR
            );
            CREATE TABLE IF NOT EXISTS generated_questions (
                q_id VARCHAR PRIMARY KEY,
                doc_id VARCHAR,
                sentence_id VARCHAR,
                question VARCHAR,
                source_text VARCHAR
            );
            """
        )

    def index_file(self, path: str | Path) -> dict:
        p = Path(path)
        text = read_document(p)
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        doc_id = p.name

        tokens = tokenize_text(text, self.dictionary)
        self.dictionary.save_generated()

        self.conn.execute("DELETE FROM sentences WHERE doc_id = ?", [doc_id])
        self.conn.execute("DELETE FROM chunks WHERE doc_id = ?", [doc_id])
        self.conn.execute("DELETE FROM documents WHERE doc_id = ?", [doc_id])
        self.conn.execute(
            "INSERT INTO documents VALUES (?, ?, ?, ?)",
            [doc_id, str(p), sha, len(tokens)],
        )

        chunks = _chunk_text(text)
        for idx, chunk in enumerate(chunks):
            chunk_id = f"{doc_id}#{idx}"
            c_tokens = tokenize_text(chunk, self.dictionary)
            stems = [t.stem for t in c_tokens if t.stem.isalnum()]
            self.conn.execute(
                "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                [chunk_id, doc_id, idx, chunk, json.dumps(stems)],
            )
            # Catalog sentences and update token graph
            for s_idx, raw_sent in enumerate(chunk.splitlines()):
                sent = raw_sent.strip()
                if len(sent) < 12 or sent.startswith("#"):
                    continue
                s_tokens = tokenize_text(sent, self.dictionary)
                t_ids = [t.token_id for t in s_tokens if t.normalized.isalnum()]
                if len(t_ids) < 3:
                    continue
                analysis = analyze_phrase(sent, has_context=True)
                sent_id = f"{chunk_id}:s{s_idx}"
                self.conn.execute(
                    "INSERT OR REPLACE INTO sentences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        sent_id,
                        doc_id,
                        chunk_id,
                        sent,
                        analysis.subject,
                        analysis.predicate,
                        analysis.intent,
                        analysis.logical_scope,
                        json.dumps(t_ids),
                    ],
                )
                for a, b in zip(t_ids, t_ids[1:]):
                    self.conn.execute(
                        """
                        INSERT INTO token_graph (src_token_id, dst_token_id, relation, weight)
                        VALUES (?, ?, 'next_token', 1)
                        ON CONFLICT (src_token_id, dst_token_id, relation)
                        DO UPDATE SET weight = token_graph.weight + 1
                        """,
                        [a, b],
                    )
        self.dictionary.save_generated()
        return {"doc_id": doc_id, "chunks": len(chunks), "tokens": len(tokens)}

    def query(self, question: str, top_k: int = 3) -> list[dict]:
        rows = self.conn.execute(
            "SELECT chunk_id, doc_id, chunk_index, content, stems_json FROM chunks"
        ).fetchall()
        if not rows:
            return []

        corpus_stems = [json.loads(r[4]) for r in rows]
        q_tokens = tokenize_text(question, self.dictionary)
        raw_stems = [t.stem for t in q_tokens if t.stem.isalnum()]
        q_stems = [s for s in raw_stems if s not in _STOP_STEMS] or raw_stems

        if len(rows) == 1:
            q_set = set(q_stems)
            scores = [float(len(q_set & set(c_stems))) for c_stems in corpus_stems]
        else:
            bm25 = BM25Okapi(corpus_stems)
            scores = bm25.get_scores(q_stems)

        ranked = sorted(
            zip(scores, rows),
            key=lambda x: x[0],
            reverse=True,
        )[:top_k]

        return [
            {
                "chunk_id": r[0],
                "doc_id": r[1],
                "chunk_index": r[2],
                "score": float(score),
                "content": r[3],
            }
            for score, r in ranked
            if score > 0
        ]

    def summarize_query(self, question: str, top_k: int = 3) -> str:
        recalled = self.recall_qa(question)
        if recalled:
            return f"[Recalled from QA Memory] {recalled['answer_text']} (note: {recalled['clarification_note']})"
        hits = self.query(question, top_k=top_k)
        if not hits:
            return "Insufficient indexed information to answer this query."
        parts = [f"Deterministic summary from {len(hits)} matching section(s):"]
        for i, hit in enumerate(hits, 1):
            snippet = " ".join(line.strip() for line in hit["content"].splitlines()[:15] if line.strip())
            parts.append(f"{i}. [{hit['doc_id']}#{hit['chunk_index']}] (score={hit['score']:.2f}): {snippet}")
        self.remember_qa(question, hits[0]["chunk_id"], parts[1], "auto_bm25")
        return "\n".join(parts)

    def recall_qa(self, question: str) -> dict | None:
        qa_id = hashlib.sha256(question.strip().lower().encode("utf-8")).hexdigest()[:16]
        row = self.conn.execute(
            "SELECT question, intent, subject, predicate, chosen_sentence_id, answer_text, clarification_note FROM qa_memory WHERE qa_id = ?",
            [qa_id],
        ).fetchone()
        if not row:
            return None
        return {
            "question": row[0],
            "intent": row[1],
            "subject": row[2],
            "predicate": row[3],
            "chosen_sentence_id": row[4],
            "answer_text": row[5],
            "clarification_note": row[6],
        }

    def remember_qa(self, question: str, chosen_sentence_id: str, answer_text: str, clarification_note: str = "") -> None:
        qa_id = hashlib.sha256(question.strip().lower().encode("utf-8")).hexdigest()[:16]
        analysis = analyze_phrase(question, has_context=True)
        self.conn.execute(
            "INSERT OR REPLACE INTO qa_memory VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                qa_id,
                question,
                analysis.intent,
                analysis.subject,
                analysis.predicate,
                chosen_sentence_id,
                answer_text,
                clarification_note,
            ],
        )

    def propose_clarifications(self, question: str, top_k: int = 3) -> list[dict]:
        """Match question token IDs against cataloged sentences to propose clarifications."""
        q_tokens = tokenize_text(question, self.dictionary)
        q_ids = {t.token_id for t in q_tokens if t.normalized.isalnum()}
        if not q_ids:
            return []
        rows = self.conn.execute(
            "SELECT sentence_id, doc_id, text, subject, predicate, intent, token_ids_json FROM sentences"
        ).fetchall()
        scored: list[tuple[int, tuple]] = []
        for r in rows:
            s_ids = set(json.loads(r[6]))
            overlap = len(q_ids & s_ids)
            if overlap > 0:
                scored.append((overlap, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            {
                "sentence_id": r[0],
                "doc_id": r[1],
                "text": r[2],
                "subject": r[3],
                "predicate": r[4],
                "intent": r[5],
                "token_overlap": ov,
            }
            for ov, r in scored[:top_k]
        ]

    def generate_questions(self, limit: int = 20, doc_id: str | None = None) -> list[dict]:
        """Deterministically generate and store possible questions from cataloged sentences."""
        query = (
            "SELECT sentence_id, doc_id, text, subject, predicate "
            "FROM sentences "
            "WHERE subject IS NOT NULL AND predicate IS NOT NULL "
        )
        params: list = []
        if doc_id:
            query += "AND doc_id = ? "
            params.append(doc_id)
        query += "LIMIT ?"
        params.append(limit * 3)

        rows = self.conn.execute(query, params).fetchall()
        generated: list[dict] = []
        seen_q: set[str] = set()

        for sent_id, d_id, text, subj, pred in rows:
            subj_clean = subj.strip(" `\"'.,:;()[]")
            if len(subj_clean) < 3 or len(subj_clean.split()) > 5:
                continue
            pred_lower = pred.strip().lower()
            if pred_lower.startswith(("is ", "are ")):
                q = f"What {pred_lower.split()[0]} {subj_clean}?"
            else:
                q = f"How does {subj_clean} work?"

            if q.lower() in seen_q:
                continue
            seen_q.add(q.lower())
            q_id = hashlib.sha256(q.lower().encode("utf-8")).hexdigest()[:16]
            self.conn.execute(
                "INSERT OR REPLACE INTO generated_questions VALUES (?, ?, ?, ?, ?)",
                [q_id, d_id, sent_id, q, text],
            )
            generated.append({"q_id": q_id, "doc_id": d_id, "sentence_id": sent_id, "question": q, "source_text": text})
            if len(generated) >= limit:
                break
        return generated
