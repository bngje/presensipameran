"""Pure-Python TF-IDF + BM25F multi-field ranking engine for exhibition booths.

Academic basis:
- TF-IDF: Salton, G., & Buckley, C. (1988). Term-weighting approaches in automatic text retrieval.
  Information Processing & Management, 24(5), 513-523.
- BM25F: Robertson, S. E., Zaragoza, H., & Taylor, M. J. (2004). Simple BM25 extension to multiple
  weighted fields. ACM CIKM '04, pp. 42-49; Robertson, S., & Zaragoza, H. (2009). The Probabilistic
  Relevance Framework: BM25 and Beyond. Foundations and Trends in Information Retrieval, 3(4), 333-389.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

# Indonesian + English stopwords so TF-IDF highlights substantive exhibition vocabulary
STOPWORDS = frozenset(
    {
        "yang",
        "dan",
        "di",
        "ke",
        "dari",
        "pada",
        "untuk",
        "dengan",
        "atau",
        "ini",
        "itu",
        "juga",
        "adalah",
        "sebagai",
        "dalam",
        "oleh",
        "serta",
        "agar",
        "karena",
        "saat",
        "bisa",
        "dapat",
        "sangat",
        "sekali",
        "lebih",
        "kurang",
        "sudah",
        "telah",
        "akan",
        "masih",
        "belum",
        "tidak",
        "bukan",
        "ada",
        "para",
        "bagi",
        "secara",
        "antara",
        "terhadap",
        "melalui",
        "tentang",
        "seperti",
        "hanya",
        "namun",
        "tetapi",
        "tapi",
        "jika",
        "bila",
        "kalau",
        "ketika",
        "setelah",
        "sebelum",
        "seluruh",
        "semua",
        "banyak",
        "sedikit",
        "cukup",
        "nya",
        "pun",
        "lah",
        "kah",
        "stan",
        "booth",
        "pameran",
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "are",
        "was",
        "were",
        "from",
        "into",
    }
)

TOKEN_RE = re.compile(r"[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)?")


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """Normalize and tokenize text into lowercase alphanumeric/hyphenated terms."""
    if not text:
        return []
    tokens = [m.group(0).lower() for m in TOKEN_RE.finditer(text)]
    if remove_stopwords:
        return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]
    return [t for t in tokens if len(t) > 1]


@dataclass(frozen=True)
class FieldConfig:
    """BM25F field hyper-parameters: weight w_f and length normalization b_f."""

    weight: float
    b: float


# Multi-field configuration for exhibition booths:
# Verified visitor comments carry highest weight (3.0) followed by booth name (2.5),
# tags/category (2.0), and official description (1.2).
DEFAULT_FIELD_CONFIG: dict[str, FieldConfig] = {
    "name": FieldConfig(weight=2.5, b=0.50),
    "tags": FieldConfig(weight=2.0, b=0.40),
    "description": FieldConfig(weight=1.2, b=0.75),
    "comments": FieldConfig(weight=3.0, b=0.75),
}


@dataclass
class BoothDocument:
    """Structured multi-field representation of an exhibition booth."""

    booth_id: int
    barcode: str
    name: str
    category: str
    tags: str
    location: str
    exhibitor: str
    description: str
    comments: list[str]
    ratings: list[int]
    visit_count: int

    def field_tokens(self) -> dict[str, list[str]]:
        """Tokenize each booth field separately for BM25F."""
        joined_tags = f"{self.category} {self.tags}".replace("-", " ")
        joined_comments = " ".join(self.comments)
        return {
            "name": tokenize(self.name),
            "tags": tokenize(joined_tags),
            "description": tokenize(self.description),
            "comments": tokenize(joined_comments),
        }

    def combined_comment_tokens(self) -> list[str]:
        """Return all non-stopword tokens from visitor comments."""
        return tokenize(" ".join(self.comments))


def compute_tfidf_corpus_stats(
    docs: list[BoothDocument], top_k: int = 12
) -> tuple[dict[str, float], list[tuple[str, float]], dict[int, float]]:
    """Compute corpus-level TF-IDF statistics and per-booth comment informativeness.

    Returns:
        idf_map: Smooth IDF value for every term in the combined booth+comment corpus.
        global_query_terms: Top-K salient terms extracted purely by TF-IDF from the corpus.
        comment_informativeness: Normalized TF-IDF richness score [0, 1] per booth_id.
    """
    n_docs = len(docs)
    if n_docs == 0:
        return {}, [], {}

    doc_term_counts: dict[int, Counter[str]] = {}
    df_counts: Counter[str] = Counter()

    for doc in docs:
        ft = doc.field_tokens()
        merged = ft["name"] + ft["tags"] + ft["description"] + ft["comments"]
        counts = Counter(merged)
        doc_term_counts[doc.booth_id] = counts
        for term in counts.keys():
            df_counts[term] += 1

    # Smooth IDF (Salton-inspired log scaling with +1 floor to remain non-negative)
    idf_map: dict[str, float] = {
        term: math.log((1.0 + n_docs) / (1.0 + df)) + 1.0
        for term, df in df_counts.items()
    }

    # Aggregate TF-IDF across the exhibition corpus to extract algorithmically
    # representative query terms Q_global (no user intervention).
    corpus_tfidf: Counter[str] = Counter()
    for counts in doc_term_counts.values():
        doc_len = sum(counts.values()) or 1
        for term, tf in counts.items():
            sublinear_tf = 1.0 + math.log(tf) if tf > 0 else 0.0
            norm_tf = sublinear_tf / math.sqrt(doc_len)
            corpus_tfidf[term] += norm_tf * idf_map[term]

    top_terms = corpus_tfidf.most_common(top_k)
    max_term_score = top_terms[0][1] if top_terms else 1.0
    global_query_terms = [
        (term, round(score / max_term_score, 4)) for term, score in top_terms
    ]

    # Measure comment lexical informativeness via mean TF-IDF weight * log diversity
    raw_info: dict[int, float] = {}
    for doc in docs:
        c_tokens = doc.combined_comment_tokens()
        if not c_tokens:
            raw_info[doc.booth_id] = 0.0
            continue
        c_counts = Counter(c_tokens)
        total_c = len(c_tokens)
        tfidf_sum = sum(
            (1.0 + math.log(tf)) * idf_map.get(term, 1.0)
            for term, tf in c_counts.items()
        )
        # Reward substantive unique vocabulary while damping repetition
        diversity_factor = math.log1p(len(c_counts)) / math.log1p(total_c) if total_c > 0 else 0.0
        raw_info[doc.booth_id] = (tfidf_sum / max(1.0, math.sqrt(total_c))) * (0.5 + 0.5 * diversity_factor)

    max_info = max(raw_info.values()) if raw_info else 0.0
    comment_informativeness = {
        bid: (val / max_info if max_info > 0 else 0.0)
        for bid, val in raw_info.items()
    }

    return idf_map, global_query_terms, comment_informativeness


def compute_bm25f_scores(
    docs: list[BoothDocument],
    weighted_query: list[tuple[str, float]],
    k1: float = 1.2,
    field_config: dict[str, FieldConfig] | None = None,
) -> tuple[dict[int, float], dict[int, dict[str, float]]]:
    """Compute BM25F scores across weighted booth fields (Robertson et al., 2004).

    Formula:
        pseudo_tf(t, d) = sum_f [ (w_f * tf_{t,d,f}) / ((1 - b_f) + b_f * (len_{d,f} / avgdl_f)) ]
        BM25F(Q, d) = sum_{t in Q} q_weight(t) * IDF_bm25(t) * (pseudo_tf / (k1 + pseudo_tf))
    """
    cfg = field_config or DEFAULT_FIELD_CONFIG
    n_docs = len(docs)
    if n_docs == 0 or not weighted_query:
        return {d.booth_id: 0.0 for d in docs}, {d.booth_id: {} for d in docs}

    tokenized_docs: dict[int, dict[str, list[str]]] = {
        d.booth_id: d.field_tokens() for d in docs
    }
    term_freqs: dict[int, dict[str, Counter[str]]] = {
        bid: {fname: Counter(tokens) for fname, tokens in fields.items()}
        for bid, fields in tokenized_docs.items()
    }

    # Average length per field across all booths
    avgdl: dict[str, float] = {}
    for fname in cfg:
        total_len = sum(len(tokenized_docs[d.booth_id][fname]) for d in docs)
        avgdl[fname] = (total_len / n_docs) if total_len > 0 else 1.0

    # Document frequency of each term across the entire booth (any field)
    doc_freq: Counter[str] = Counter()
    for bid, fields in term_freqs.items():
        unique_terms: set[str] = set()
        for counts in fields.values():
            unique_terms.update(counts.keys())
        for t in unique_terms:
            doc_freq[t] += 1

    scores: dict[int, float] = {}
    field_contributions: dict[int, dict[str, float]] = {}

    for d in docs:
        bid = d.booth_id
        total_score = 0.0
        per_field_contrib: dict[str, float] = {fname: 0.0 for fname in cfg}

        for q_term, q_weight in weighted_query:
            df = doc_freq.get(q_term, 0)
            # Robertson-Sparck Jones smooth IDF
            idf = math.log(((n_docs - df + 0.5) / (df + 0.5)) + 1.0)

            pseudo_tf = 0.0
            field_pseudo: dict[str, float] = {}
            for fname, fcfg in cfg.items():
                tf_f = term_freqs[bid][fname].get(q_term, 0)
                if tf_f == 0:
                    field_pseudo[fname] = 0.0
                    continue
                len_f = len(tokenized_docs[bid][fname])
                norm = (1.0 - fcfg.b) + fcfg.b * (len_f / avgdl[fname])
                contrib_f = (fcfg.weight * tf_f) / max(norm, 1e-6)
                field_pseudo[fname] = contrib_f
                pseudo_tf += contrib_f

            if pseudo_tf > 0:
                saturated = pseudo_tf / (k1 + pseudo_tf)
                term_score = q_weight * idf * saturated
                total_score += term_score
                for fname, fp in field_pseudo.items():
                    if fp > 0:
                        per_field_contrib[fname] += term_score * (fp / pseudo_tf)

        scores[bid] = total_score
        field_contributions[bid] = {
            fname: round(val, 4) for fname, val in per_field_contrib.items()
        }

    return scores, field_contributions


def compute_bayesian_rating(
    ratings: list[int], global_mean: float, confidence_c: float = 3.0
) -> float:
    """Compute Bayesian-smoothed average rating to prevent cold-start sample bias."""
    if not ratings:
        return global_mean
    return (confidence_c * global_mean + sum(ratings)) / (confidence_c + len(ratings))


def compute_global_ranking(docs: list[BoothDocument]) -> dict[str, Any]:
    """Compute the strict algorithm-determined Global Ranking for all booths.

    The ranking order is determined exclusively by the algorithm (never by manual
    user sorting or upvoting) using:
      1. BM25F multi-field score against TF-IDF extracted global query terms (40%)
      2. TF-IDF comment lexical informativeness (20%)
      3. Bayesian-smoothed verified star rating (25%)
      4. Log-saturated verified barcode visits (15%)
    """
    if not docs:
        return {
            "algorithm": "TF-IDF + BM25F Hybrid Multi-Field Global Ranking",
            "user_controlled": False,
            "weights": {"bm25f": 0.40, "tfidf_info": 0.20, "bayesian_rating": 0.25, "verified_visits": 0.15},
            "global_query_terms": [],
            "rankings": [],
        }

    _, global_query_terms, comment_info = compute_tfidf_corpus_stats(docs, top_k=12)
    bm25f_raw, field_contribs = compute_bm25f_scores(docs, global_query_terms, k1=1.2)

    max_bm25f = max(bm25f_raw.values()) if bm25f_raw else 0.0
    max_visits = max((d.visit_count for d in docs), default=0)

    all_ratings = [r for d in docs for r in d.ratings]
    global_mean_rating = (sum(all_ratings) / len(all_ratings)) if all_ratings else 3.5

    ranked_items: list[dict[str, Any]] = []
    for d in docs:
        bid = d.booth_id
        bm25f_norm = (bm25f_raw[bid] / max_bm25f) if max_bm25f > 0 else 0.0
        tfidf_info_norm = comment_info.get(bid, 0.0)

        raw_avg_rating = (sum(d.ratings) / len(d.ratings)) if d.ratings else 0.0
        bayes_rating = compute_bayesian_rating(d.ratings, global_mean_rating, confidence_c=3.0)
        bayes_rating_norm = max(0.0, min(1.0, (bayes_rating - 1.0) / 4.0))

        visit_norm = (
            math.log1p(d.visit_count) / math.log1p(max_visits)
            if max_visits > 0
            else 0.0
        )

        final_score = 100.0 * (
            0.40 * bm25f_norm
            + 0.20 * tfidf_info_norm
            + 0.25 * bayes_rating_norm
            + 0.15 * visit_norm
        )

        ranked_items.append(
            {
                "booth_id": bid,
                "barcode": d.barcode,
                "name": d.name,
                "category": d.category,
                "tags": d.tags,
                "location": d.location,
                "exhibitor": d.exhibitor,
                "description": d.description,
                "visit_count": d.visit_count,
                "review_count": len(d.ratings),
                "avg_rating": round(raw_avg_rating, 2),
                "bayesian_rating": round(bayes_rating, 2),
                "global_score": round(final_score, 2),
                "breakdown": {
                    "bm25f_raw": round(bm25f_raw[bid], 4),
                    "bm25f_norm": round(bm25f_norm * 100, 1),
                    "tfidf_info_norm": round(tfidf_info_norm * 100, 1),
                    "bayesian_rating_norm": round(bayes_rating_norm * 100, 1),
                    "visit_norm": round(visit_norm * 100, 1),
                    "bm25f_field_contributions": field_contribs[bid],
                },
            }
        )

    # Deterministic algorithmic ordering (tie-breakers: global_score, bm25f_raw, visit_count, booth_id)
    ranked_items.sort(
        key=lambda item: (
            -item["global_score"],
            -item["breakdown"]["bm25f_raw"],
            -item["visit_count"],
            item["booth_id"],
        )
    )
    for idx, item in enumerate(ranked_items, start=1):
        item["rank"] = idx

    return {
        "algorithm": "TF-IDF + BM25F Hybrid Multi-Field Global Ranking",
        "user_controlled": False,
        "global_mean_rating": round(global_mean_rating, 2),
        "weights": {
            "bm25f": 0.40,
            "tfidf_info": 0.20,
            "bayesian_rating": 0.25,
            "verified_visits": 0.15,
        },
        "global_query_terms": [
            {"term": term, "tfidf_weight": weight} for term, weight in global_query_terms
        ],
        "rankings": ranked_items,
    }
