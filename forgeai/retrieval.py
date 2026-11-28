"""Lexical retrieval over chunks with TF-IDF.

The public surface is deliberately tiny (`Index(chunks).search(query, k)`) so an
embedding-based retriever can replace it later without touching callers.
"""

from __future__ import annotations

import re
from typing import Protocol

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from .schemas import Chunk

# scikit-learn's stop list drops real content words ("part", "system", "fire", "full"...),
# which made "spare part" match nothing in a parts catalogue. Keep those.
_KEEP = {"part", "system", "fire", "bill", "full", "interest", "front", "back", "side",
         "bottom", "name", "empty", "mill", "amount"}
STOP_WORDS = frozenset(ENGLISH_STOP_WORDS - _KEEP)
# Letters/digits only, so underscores split CSV headers: "part_no" -> "part", "no".
_WORD = re.compile(r"[^\W_]{2,}")


def stem(word: str) -> str:
    """Tiny, conservative suffix folding so common variants share one term.

    catalogue -> catalog, policies -> policy, spares -> spare. Deliberately not a full
    stemmer: it only needs to be consistent, because documents and queries both use it.
    shortcut: English plurals/-ogue only; swap for a real stemmer if other languages appear.
    """
    if len(word) > 5 and word.endswith("ogue"):
        return word[:-2]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("sses"):
        return word[:-2]  # classes -> class, addresses -> address
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """Lowercase words, minus stop words, with light stemming. Used for docs AND queries."""
    return [stem(w) for w in _WORD.findall(text.lower()) if w not in STOP_WORDS]


class Retriever(Protocol):
    """Anything that can rank chunks for a query. Scores are in [0, 1], higher is better."""

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]: ...


class Index:
    """TF-IDF index: unigrams + bigrams over `tokenize` (stop words removed, light stemming),
    with sublinear term frequency."""

    def __init__(self, chunks: list[Chunk]) -> None:
        if not chunks:
            raise ValueError("cannot build an index from zero chunks")
        self.chunks = list(chunks)
        # Stop words are removed inside `tokenize`, so sklearn's own list stays off.
        self._vectorizer = TfidfVectorizer(tokenizer=tokenize, token_pattern=None, lowercase=False,
                                           ngram_range=(1, 2), sublinear_tf=True)
        try:
            self._matrix = self._vectorizer.fit_transform(c.text for c in self.chunks)
        except ValueError as exc:  # every chunk was only stopwords / punctuation
            raise ValueError("documents contain no indexable words") from exc

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        """Top-k chunks by cosine similarity. Chunks with zero overlap are left out."""
        query_vec = self._vectorizer.transform([query])
        # Rows are L2-normalised by TfidfVectorizer, so a dot product is the cosine.
        scores = (self._matrix @ query_vec.T).toarray().ravel()
        best = np.argsort(-scores, kind="stable")[:k]
        return [(self.chunks[i], float(scores[i])) for i in best if scores[i] > 0]
