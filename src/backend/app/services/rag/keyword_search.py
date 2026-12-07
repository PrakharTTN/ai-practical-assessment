"""Keyword ranking (BM25) and rank fusion for hybrid retrieval.

Dense embeddings match meaning but handle short codes ("P2", "TCK-1001") poorly. BM25 scores
exact term overlap, weighted so rare terms count more than common ones. The two rankings are
merged with Reciprocal Rank Fusion, which uses ranks only, so the two score scales never need
to be compared.

Implemented here (about 40 lines) rather than adding a dependency: the corpus is small and the
algorithm is standard.
"""

import math
import re
from collections import Counter, defaultdict

# Common words that carry no retrieval signal. Deliberately short: words like "can" or "should"
# matter for policy questions and are left in.
STOPWORDS = frozenset(
    {
        "a", "an", "the", "is", "are", "was", "were", "be", "of", "to", "in", "on", "at", "for",
        "by", "from", "with", "and", "or", "if", "it", "this", "that", "what", "which", "who",
        "how", "do", "does", "i", "my", "me", "your", "you", "as",
    }
)

_TOKEN = re.compile(r"[a-z0-9]+")
RRF_K = 60  # standard Reciprocal Rank Fusion constant


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens. "TCK-1001" -> ["tck", "1001"]; "P2" -> ["p2"]."""
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


class Bm25Index:
    def __init__(self, documents: list[str], *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._tokens = [tokenize(d) for d in documents]
        self._tf = [Counter(t) for t in self._tokens]
        self._lengths = [len(t) for t in self._tokens]
        n = len(documents)
        self._avgdl = (sum(self._lengths) / n) if n else 0.0

        doc_freq: Counter[str] = Counter()
        for tokens in self._tokens:
            doc_freq.update(set(tokens))
        # Non-negative IDF variant: a term present in every document still contributes a little.
        self._idf = {
            term: math.log(1.0 + (n - df + 0.5) / (df + 0.5)) for term, df in doc_freq.items()
        }

    def scores(self, query: str) -> list[float]:
        query_terms = set(tokenize(query))
        out: list[float] = []
        for tf, length in zip(self._tf, self._lengths):
            score = 0.0
            for term in query_terms:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                norm = 1.0 - self._b + self._b * (length / self._avgdl if self._avgdl else 0.0)
                score += self._idf[term] * (freq * (self._k1 + 1.0)) / (freq + self._k1 * norm)
            out.append(score)
        return out


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> dict[int, float]:
    """Each ranking lists document indexes best-first. Returns fused score per index."""
    fused: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, index in enumerate(ranking, start=1):
            fused[index] += 1.0 / (k + rank)
    return dict(fused)
