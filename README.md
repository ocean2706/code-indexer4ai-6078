# code-indexer4ai-6078

100% local, non-LLM codebase, documentation, and OS package indexer + deterministic Q&A / RAG engine powered by **Tree-sitter**, **DuckDB**, **Tantivy**, **scikit-learn**, **BM25**, and **FlashRank**.

## Scope & Purpose
- **RAG & Grounded Retrieval:** Builds queryable DuckDB knowledge bases (`duck4ai/*.duckdb`) from source trees, build systems, git history, OS man pages, `tldr-pages`, IANA ports, SPDX licenses, and RPM/APT package repositories.
- **Zero-Hallucination Code References:** Exact symbol, signature, line-range, and call-graph lookups (`c_functions`, `c_types`, `c_calls`, `build_deps`).
- **Trained Deterministic Q&A (No LLM):** Offline training (`train4ai.py`) builds 128-d LSA dense vectors, BM25, Tantivy full-text index, and a LUIS `LinearSVC` intent classifier; `chat4ai.py` answers queries locally with FlashRank ONNX reranking.

## Structure
- `inde4ai.py` — Modular codebase & build-system indexer (`duck4ai/*_kb.duckdb`)
- `man4ai.py` — Fedora RPM man-page DuckDB indexer (`duck4ai/man_kb.duckdb`)
- `pkg-kb/pkg4ai.py` — Unified RPM & APT/Debian package + dependency scraper (`duck4ai/*.pkginfo.duckdb`)
- `git4ai.py` — Multi-repo git commit history indexer (`duck4ai/git_history.duckdb`)
- `summarize4ai.py` — 3-layer Markdown summary generator (`duck4ai/summaries/`)
- `train4ai.py` — Offline trainer for LSA vectors, BM25, Tantivy (`duck4ai/tantivy_idx/`), and LUIS (`duck4ai/luis_model.pkl`)
- `chat4ai.py` — 100% local deterministic Q&A / LUIS + Vector/BM25 + FlashRank CLI
- `extractors/` — Modular AST (`c_extractor.py`), build-system (`build_extractor.py`: Autoconf, Maven, Ant/Ivy, Gradle, Cargo, CMake, Meson, AOSP, Mozilla, Kernel, BSD, Bazel, Nix, Python, Node/Next.js, Go), and man-page (`man_extractor.py`) extractors
- `Q-and-A.test.md` / `Q-and-A.1000.test.md` — 100-question and 1,000-question deterministic evaluation suites
