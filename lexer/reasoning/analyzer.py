"""Deterministic subject, predicate, intent, logical scope, and reason analyzer."""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict

_COPULA_VERBS = {"is", "are", "was", "were", "am", "be", "being", "been", "seems", "appears"}
_STOP_SUBJECTS = {"the", "a", "an", "this", "that", "these", "those"}
_DEDUCTIVE_EQ_RE = re.compile(r"\b([a-zA-Z_]\w*)\s*=\s*([a-zA-Z_]\w*)\b")


@dataclass
class ReasoningResult:
    text: str
    subject: str | None
    predicate: str | None
    intent: str
    logical_scope: str
    reason: str
    sufficient_info: bool
    deductions: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _extract_subject_predicate(text: str) -> tuple[str | None, str | None]:
    cleaned = text.strip().rstrip(".?!")
    words = cleaned.split()
    if not words:
        return None, None

    # Handle conditional prefix for clause extraction
    lower_words = [w.lower() for w in words]
    for idx, lw in enumerate(lower_words):
        if lw in _COPULA_VERBS and idx > 0:
            subj_tokens = [w for w in words[:idx] if w.lower() not in _STOP_SUBJECTS and w.lower() != "if"]
            subj = " ".join(subj_tokens) if subj_tokens else words[idx - 1]
            pred = " ".join(words[idx:])
            return subj, pred

    # Fallback: first noun-like token vs rest
    subj_tokens = [w for w in words[:2] if w.lower() not in _STOP_SUBJECTS]
    subj = subj_tokens[0] if subj_tokens else words[0]
    pred = " ".join(words[1:]) if len(words) > 1 else None
    return subj, pred


def _extract_transitive_equalities(text: str) -> list[str]:
    pairs = _DEDUCTIVE_EQ_RE.findall(text)
    if len(pairs) < 2:
        return []
    adj: dict[str, set[str]] = {}
    for left, right in pairs:
        adj.setdefault(left, set()).add(right)
        adj.setdefault(right, set()).add(left)

    deductions: list[str] = []
    seen_pairs = set(pairs) | {(b, a) for a, b in pairs}
    for start in adj:
        for mid in adj[start]:
            for end in adj.get(mid, ()):
                if end != start and (start, end) not in seen_pairs:
                    deductions.append(f"{start} = {end}")
                    seen_pairs.add((start, end))
                    seen_pairs.add((end, start))
    return deductions


def analyze_phrase(text: str, has_context: bool = False) -> ReasoningResult:
    """Deterministically analyze subject, predicate, intent, logical scope, and reason."""
    lower = text.lower().strip()
    eq_pairs = _DEDUCTIVE_EQ_RE.findall(text)
    deductions = _extract_transitive_equalities(text)

    # 1. Deductive logic (e.g. "if a=b and b=c ...")
    if eq_pairs or ("if " in lower and (" then " in lower or "therefore" in lower or "and " in lower and "=" in lower)):
        vars_involved = ", ".join(dict.fromkeys(v for pair in eq_pairs for v in pair)) or "variables"
        return ReasoningResult(
            text=text,
            subject=vars_involved,
            predicate=" and ".join(f"{a}={b}" for a, b in eq_pairs) if eq_pairs else text,
            intent="deductive",
            logical_scope="deductive_logic",
            reason="Equational/conditional premises detected; transitive or deductive inference applies.",
            sufficient_info=bool(deductions) or has_context,
            deductions=deductions,
        )

    # 2. Conditional + Interrogative (compare / chain_of_thought)
    if lower.startswith("if ") and any(q in lower for q in ("why ", "how ", "what ", "?")):
        subj, pred = _extract_subject_predicate(text)
        return ReasoningResult(
            text=text,
            subject=subj,
            predicate=pred,
            intent="compare / chain_of_thought",
            logical_scope="conditional_interrogative",
            reason="Conditional premise paired with an interrogative; requires multi-step comparison.",
            sufficient_info=has_context,
            deductions=[],
        )

    # 3. Procedural / Information-seeking query ("how to ...", "what is ...", etc.)
    if any(lower.startswith(prefix) for prefix in ("how to ", "how do ", "what is ", "explain ", "summarize ")) or lower.endswith("?"):
        subj, pred = _extract_subject_predicate(text)
        return ReasoningResult(
            text=text,
            subject=subj,
            predicate=pred,
            intent="procedural_query" if "how " in lower else "information_query",
            logical_scope="document_retrieval",
            reason="Interrogative/procedural request requiring deterministic retrieval from indexed context.",
            sufficient_info=has_context,
            deductions=[],
        )

    # 4. Declarative phrase with no action/intent ("The world is good")
    subj, pred = _extract_subject_predicate(text)
    return ReasoningResult(
        text=text,
        subject=subj,
        predicate=pred,
        intent="none",
        logical_scope="declarative_assertion",
        reason="Declarative phrase without conditional, interrogative, or imperative markers; no action to take.",
        sufficient_info=True,
        deductions=[],
    )
