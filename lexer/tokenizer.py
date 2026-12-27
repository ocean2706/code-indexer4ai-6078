"""Deterministic tokenizer and open-source word-to-token dictionary manager."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from py_rust_stemmers import SnowballStemmer

STATIC_ASSETS_DIR = Path("duck4ai/lexed/static-assets")
GENERATED_ASSETS_DIR = Path("duck4ai/lexed/generated/assets")
BASE_DICT_PATH = STATIC_ASSETS_DIR / "word_to_token.json"
GEN_DICT_PATH = GENERATED_ASSETS_DIR / "token_dictionary.json"

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[-'][A-Za-z0-9_]+)*|[=<>!]+|[.,;:?!()]")
_STEMMER = SnowballStemmer("english")


@dataclass(frozen=True)
class TokenInfo:
    surface: str
    normalized: str
    stem: str
    token_id: int
    position: int


class WordToTokenDictionary:
    """Manages a separate open-source base word-to-token dictionary and generated extensions."""

    def __init__(
        self,
        base_path: Path = BASE_DICT_PATH,
        generated_path: Path = GEN_DICT_PATH,
    ) -> None:
        self.base_path = base_path
        self.generated_path = generated_path
        self.base_vocab: dict[str, int] = {}
        self.generated_vocab: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        if self.base_path.exists():
            self.base_vocab = json.loads(self.base_path.read_text(encoding="utf-8"))
        if self.generated_path.exists():
            self.generated_vocab = json.loads(self.generated_path.read_text(encoding="utf-8"))

    def save_generated(self) -> None:
        self.generated_path.parent.mkdir(parents=True, exist_ok=True)
        self.generated_path.write_text(
            json.dumps(self.generated_vocab, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def get_or_add(self, word: str) -> int:
        key = word.lower()
        if key in self.base_vocab:
            return self.base_vocab[key]
        if key in self.generated_vocab:
            return self.generated_vocab[key]
        next_id = max(
            [0, *self.base_vocab.values(), *self.generated_vocab.values()]
        ) + 1
        self.generated_vocab[key] = next_id
        return next_id


def tokenize_text(text: str, dictionary: WordToTokenDictionary | None = None) -> list[TokenInfo]:
    """Tokenize text deterministically and assign token IDs."""
    vocab = dictionary or WordToTokenDictionary()
    tokens: list[TokenInfo] = []
    for idx, match in enumerate(_TOKEN_RE.finditer(text)):
        surface = match.group(0)
        norm = surface.lower()
        stem = _STEMMER.stem_word(norm) if norm.isalnum() else norm
        tid = vocab.get_or_add(norm)
        tokens.append(
            TokenInfo(
                surface=surface,
                normalized=norm,
                stem=stem,
                token_id=tid,
                position=idx,
            )
        )
    return tokens
