"""Bounded inverted-index candidate generation and masked sparse feature scoring."""

import re
import unicodedata
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import isfinite

FEATURES = ("lexical", "acronym", "context", "identifier")
DEFAULT_WEIGHTS = {"lexical": 4, "acronym": 2, "context": 2, "identifier": 4}
LEGAL_SUFFIXES = frozenset(("sl", "sa", "ltd", "limited", "inc", "llc", "gmbh"))
CONNECTORS = frozenset(("de", "del", "la", "el", "the", "of", "and", "y"))


@dataclass(frozen=True)
class Profile:
    entity_id: str
    label: str
    context: tuple[str, ...] = ()
    identifiers: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not isinstance(self.entity_id, str) or not self.entity_id.strip():
            raise ValueError("Profile requires a stable entity ID")
        if not isinstance(self.label, str) or len(self.label) > 4096:
            raise ValueError("Profile label must be text of at most 4096 characters")
        if isinstance(self.context, str) or isinstance(self.identifiers, str):
            raise ValueError("Context and identifiers must be collections, not a string")
        if any(not isinstance(x, (tuple, list)) for x in self.identifiers):
            raise ValueError("Identifiers must be namespace/value pairs")
        object.__setattr__(self, "context", tuple(self.context))
        object.__setattr__(self, "identifiers", tuple(tuple(x) for x in self.identifiers))
        if len(self.context) > 128 or len(self.identifiers) > 128:
            raise ValueError("Profile metadata cap exceeded")
        if any(not isinstance(x, str) or len(x) > 4096 for x in self.context):
            raise ValueError("Profile context must contain bounded text labels")
        if any(
            len(x) != 2 or any(not isinstance(y, str) or not y.strip() or len(y) > 4096 for y in x)
            for x in self.identifiers
        ):
            raise ValueError("Identifiers require explicit namespace/value string pairs")


def words(text):
    folded = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    folded = re.sub(r"\b([a-z])\.\s*([a-z])\.?", r"\1\2", folded)
    return tuple(re.findall(r"[^\W_]+", folded))


def name_words(label):
    tokens = words(label)
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens = tokens[:-1]
    return tokens


def initials(tokens):
    return "".join(t[0] for t in tokens if t not in CONNECTORS)


def jaccard(a, b):
    a, b = set(a), set(b)
    return Fraction(len(a & b), len(a | b)) if a | b else None


def signals_reference(left, right):
    """Explicit observations; missing context/identifier is masked, not a zero."""
    a, b = name_words(left.label), name_words(right.label)
    signals = {}
    if a and b:
        signals["lexical"] = jaccard(a, b)
        matches = (
            a == b or (len(a) == 1 and a[0] == initials(b)) or (len(b) == 1 and b[0] == initials(a))
        )
        signals["acronym"] = Fraction(int(matches))
    ca, cb = (
        {w for x in left.context for w in words(x)},
        {w for x in right.context for w in words(x)},
    )
    if ca and cb:
        signals["context"] = jaccard(ca, cb)
    ia, ib = {}, {}
    for namespace, value in left.identifiers:
        ia.setdefault(namespace, set()).add(value)
    for namespace, value in right.identifiers:
        ib.setdefault(namespace, set()).add(value)
    shared = ia.keys() & ib.keys()
    if shared:
        signals["identifier"] = Fraction(sum(bool(ia[k] & ib[k]) for k in shared), len(shared))
    return signals


def _weights(weights):
    weights = DEFAULT_WEIGHTS if weights is None else weights
    if set(weights) - set(FEATURES):
        raise ValueError("Unknown scoring feature")
    output = {}
    for key in FEATURES:
        raw = weights.get(key, 0)
        if isinstance(raw, bool):
            raise ValueError("Weights must be finite nonnegative numbers")
        try:
            value = Fraction(str(raw))
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError("Weights must be finite nonnegative numbers") from exc
        if value < 0:
            raise ValueError("Weights must be finite nonnegative numbers")
        output[key] = value
    return output


def score_reference(signals, weights=None):
    weights = _weights(weights)
    if set(signals) - set(FEATURES):
        raise ValueError("Unknown signal")
    if any(not 0 <= value <= 1 for value in signals.values()):
        raise ValueError("Signals must be finite observed values in [0,1]")
    signals = {key: Fraction(str(value)) for key, value in signals.items()}
    denominator = sum(weights[key] for key in signals)
    return (
        sum(weights[key] * value for key, value in signals.items()) / denominator
        if denominator
        else None
    )


def sparse_scores(observations, weights=None):
    import numpy as np
    from scipy.sparse import csr_matrix

    weights = _weights(weights)
    scale = max(weights.values())
    normalized = [float(weights[key] / scale) if scale else 0.0 for key in FEATURES]
    if any(
        weights[key] > 0 and value == 0 for key, value in zip(FEATURES, normalized, strict=True)
    ):
        raise ValueError("Weight dynamic range is unsupported by sparse floating-point scoring")
    rows, cols, data = [], [], []
    for row, signals in enumerate(observations):
        score_reference(signals, weights)  # Validate the feature domain independently.
        for key, value in signals.items():
            rows.append(row)
            cols.append(FEATURES.index(key))
            data.append(float(value))
    shape = len(observations), len(FEATURES)
    matrix = csr_matrix((data, (rows, cols)), shape=shape, dtype=float)
    observed = csr_matrix((np.ones(len(rows), dtype=bool), (rows, cols)), shape=shape, dtype=bool)
    numerator, denominator = matrix @ np.array(normalized), observed @ np.array(normalized)
    scores = tuple(
        float(n / d) if d > 0 else None for n, d in zip(numerator, denominator, strict=True)
    )
    if any(score is not None and not isfinite(score) for score in scores):
        raise ValueError("Nonfinite score")
    return scores, matrix, observed


@dataclass(frozen=True)
class Candidate:
    left: str
    right: str
    score: float | None
    signals: dict[str, Fraction]
    blocked_reason: str | None


@dataclass(frozen=True)
class Candidates:
    candidates: tuple[Candidate, ...]
    pairs: tuple[tuple[str, str], ...]
    feature_values: object
    observed_mask: object
    truncated: bool
    skipped_blocks: tuple[str, ...]
    assumptions: tuple[str, ...] = (
        "Similarity scores are compatibility signals, not probabilities or identity decisions.",
        "Blocking and top-k selection can miss matches; no automatic equivalences are created.",
    )


def match_candidates(
    profiles, *, state=None, weights=None, top_k=5, max_pairs=20000, max_block_size=128
):
    """Use sparse postings, never a dense all-pairs or entity-squared feature tensor."""
    for name, value in [
        ("top_k", top_k),
        ("max_pairs", max_pairs),
        ("max_block_size", max_block_size),
    ]:
        if type(value) is not int or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    by_id = {}
    for profile in profiles:
        if profile.entity_id in by_id:
            raise ValueError("Duplicate profile entity ID")
        by_id[profile.entity_id] = profile
        if len(by_id) > 100000:
            raise ValueError("Candidate profile cap exceeded")
    if state is not None and not by_id.keys() <= state.class_of.keys():
        raise ValueError("Profiles must reference entities in the supplied identity state")
    postings = {}
    for profile in by_id.values():
        tokens = name_words(profile.label)
        keys = {f"word:{token}" for token in tokens}
        acronym = initials(tokens)
        if len(acronym) >= 2:
            keys.add(f"word:{acronym}")
        keys.update(f"context:{w}" for text in profile.context for w in words(text))
        keys.update(f"identifier:{ns}:{value}" for ns, value in profile.identifiers)
        if len(keys) > 256:
            raise ValueError("Profile blocking-key cap exceeded")
        for key in keys:
            postings.setdefault(key, []).append(profile.entity_id)
    pairs, skipped = set(), []
    truncated = False
    for key in sorted(postings):
        ids = sorted(postings[key])
        if len(ids) > max_block_size:
            skipped.append(key)
            continue
        for pair in combinations(ids, 2):
            if pair in pairs:
                continue
            if len(pairs) >= max_pairs:
                truncated = True
                break
            pairs.add(pair)
        if truncated:
            break
    ordered = tuple(sorted(pairs))
    observations = [signals_reference(by_id[a], by_id[b]) for a, b in ordered]
    scores, matrix, mask = sparse_scores(observations, weights)
    candidates = [
        Candidate(a, b, score, signals, state.conflict(a, b) if state else None)
        for (a, b), score, signals in zip(ordered, scores, observations, strict=True)
    ]
    ranked = sorted(
        candidates, key=lambda c: (-(c.score if c.score is not None else -1), c.left, c.right)
    )
    retained, counts = [], {}
    for candidate in ranked:
        if counts.get(candidate.left, 0) < top_k or counts.get(candidate.right, 0) < top_k:
            retained.append(candidate)
        counts[candidate.left] = counts.get(candidate.left, 0) + 1
        counts[candidate.right] = counts.get(candidate.right, 0) + 1
    return Candidates(
        tuple(retained), ordered, matrix, mask, truncated or bool(skipped), tuple(skipped)
    )
