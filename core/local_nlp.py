"""Small deterministic NLP helpers; no model download or network access."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "for", "from",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the",
    "this", "to", "with", "you", "your",
}


def tokenize(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", str(text or "")).casefold()
    words = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
    tokens = []
    for word in words:
        if word in _STOPWORDS or len(word) < 2:
            continue
        if len(word) > 5 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 5 and word.endswith("ing"):
            word = word[:-3]
            if len(word) > 2 and word[-1] == word[-2]:
                word = word[:-1]
        elif len(word) > 4 and word.endswith("ed"):
            word = word[:-2]
        elif len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        tokens.append(word)
    return tokens


def bm25_scores(query: list[str], documents: list[list[str]], k1: float = 1.5,
                b: float = 0.75) -> list[float]:
    if not query or not documents:
        return [0.0] * len(documents)
    doc_counts = [Counter(doc) for doc in documents]
    doc_freq = Counter(token for doc in doc_counts for token in doc)
    avg_length = sum(sum(doc.values()) for doc in doc_counts) / max(1, len(doc_counts))
    scores = []
    for counts in doc_counts:
        length = sum(counts.values())
        score = 0.0
        for token in query:
            frequency = counts.get(token, 0)
            if not frequency:
                continue
            inverse_frequency = math.log(
                1 + (len(documents) - doc_freq[token] + 0.5) / (doc_freq[token] + 0.5)
            )
            denominator = frequency + k1 * (1 - b + b * length / max(avg_length, 1))
            score += inverse_frequency * frequency * (k1 + 1) / denominator
        scores.append(score)
    return scores


def phrase_similarity(query: str, candidate: str) -> float:
    query_tokens = tokenize(query)
    candidate_tokens = tokenize(candidate)
    if not query_tokens or not candidate_tokens:
        return 0.0
    query_set = set(query_tokens)
    candidate_set = set(candidate_tokens)
    overlap = len(query_set & candidate_set)
    if not overlap:
        return 0.0
    precision = overlap / len(candidate_set)
    recall = overlap / len(query_set)
    return 2 * precision * recall / (precision + recall)
