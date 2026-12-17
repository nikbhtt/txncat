"""Similarity fallback for transactions no rule matched.

Narrations for the same merchant vary (different UPI handles, store numbers,
city suffixes), so exact rules miss them. We compare the merchant text of an
unmatched transaction with every already-labelled transaction (rule hits plus
the user's own corrections) using TF-IDF over character 3-grams and cosine
similarity, then take a similarity-weighted vote over the k nearest. Pure Python:
no model download, deterministic, and fast enough for a year of statements.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass


# Words that appear in many merchant names and say nothing about the category.
GENERIC = {
    "INDIA", "PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "CO", "COM", "IN", "THE", "AND", "&",
    "TECHNOLOGIES", "TECHNOLOGY", "SERVICES", "SOLUTIONS", "SYSTEMS", "PAYMENTS", "RETAIL", "ONLINE",
}


def normalise(text: str) -> str:
    words = [w for w in text.upper().split() if w not in GENERIC]
    return " ".join(words) or text.upper()


def brand(text: str) -> str:
    """First meaningful word: AMAZONPAY, ZEPTONOW, UBERINDIA..."""
    return normalise(text).split()[0] if text.strip() else ""


def ngrams(text: str, n: int = 3) -> Counter:
    t = f"  {' '.join(text.lower().split())}  "
    return Counter(t[i : i + n] for i in range(len(t) - n + 1))


@dataclass
class Suggestion:
    category: str
    score: float  # best similarity, discounted when the neighbours disagree; 0..1
    neighbour: str
    similarity: float


class SimilarityIndex:
    def __init__(self, k: int = 5):
        self.k = k
        self.docs: list[tuple[str, str]] = []  # (text, category)
        self._bvecs: list[dict[str, float]] = []
        self._vecs: list[dict[str, float]] = []
        self._idf: dict[str, float] = {}

    def fit(self, labelled: list[tuple[str, str]]) -> "SimilarityIndex":
        # De-duplicate identical (text, category) pairs so one frequent merchant
        # does not drown out the vote.
        self.docs = sorted({(t, c) for t, c in labelled if t.strip()})
        counts = [ngrams(normalise(t)) for t, _ in self.docs]
        brands = [ngrams(brand(t)) for t, _ in self.docs]
        df: Counter = Counter()
        for c in counts + brands:
            df.update(c.keys())
        n = len(counts)
        self._idf = {g: math.log((1 + n) / (1 + d)) + 1.0 for g, d in df.items()}
        self._vecs = [self._vector(c) for c in counts]
        self._bvecs = [self._vector(c) for c in brands]
        return self

    def _vector(self, grams: Counter) -> dict[str, float]:
        # Grams never seen in the labelled set carry no evidence, so they get the
        # smallest weight instead of the largest.
        vec = {g: tf * self._idf.get(g, 1.0) for g, tf in grams.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {g: v / norm for g, v in vec.items()}

    def suggest(self, text: str) -> Suggestion | None:
        if not self.docs or not text.strip():
            return None
        q = self._vector(ngrams(normalise(text)))
        qb = self._vector(ngrams(brand(text)))
        sims = []
        for i, (vec, bvec) in enumerate(zip(self._vecs, self._bvecs)):
            full = sum(w * vec.get(g, 0.0) for g, w in q.items())
            short = sum(w * bvec.get(g, 0.0) for g, w in qb.items())
            s = max(full, short)
            if s > 0:
                sims.append((s, i))
        if not sims:
            return None
        sims.sort(reverse=True)
        # Only neighbours reasonably close to the best one get a vote, so weak
        # character overlap with unrelated merchants does not split the vote.
        top = [(s, i) for s, i in sims[: self.k] if s >= 0.5 * sims[0][0]]
        votes: dict[str, float] = defaultdict(float)
        for s, i in top:
            votes[self.docs[i][1]] += s
        category, weight = max(votes.items(), key=lambda kv: (kv[1], kv[0]))
        share = weight / sum(votes.values())
        best_s, best_i = next((s, i) for s, i in top if self.docs[i][1] == category)
        # A clear majority keeps the best similarity as the score; a split vote is discounted.
        score = best_s if share >= 0.6 else best_s * share
        return Suggestion(category, round(score, 3), self.docs[best_i][0], round(best_s, 3))
