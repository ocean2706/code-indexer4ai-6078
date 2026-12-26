# code-indexer4ai-6078

Modular codebase, build-system, and documentation indexer powered by **Tree-sitter** and **DuckDB** for AI-assisted engineering.

## Scope & Purpose
- **RAG & Grounded Retrieval:** Builds fast, queryable DuckDB knowledge bases (`duck4ai/*.duckdb`) from source trees, build scripts, and system man pages.
- **Zero-Hallucination Code References:** Enables exact symbol, signature, line-range, and call-graph lookups (`c_functions`, `c_types`, `c_calls`) before generating or editing code.
- **System & Tooling Grounding:** Indexes installed OS man pages (`index_man.py`) so AI agents verify real CLI flags and behavior instead of guessing.

## Structure
- `inde4ai.py` — Main modular codebase & documentation indexer
- `man4ai.py` — Fedora RPM man-page DuckDB indexer
- `pkg-kb/pkg4ai.py` — Unified RPM & APT/Debian package metadata scraper into DuckDB
- `extractors/` — Modular AST, build-system, and man-page extractors
