"""Invoice line matching: exact code -> fuzzy text (plus an optional unused embedding hook)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

from app.models.invoice import InvoiceLine
from app.models.purchase_order import POLine

EmbeddingFn = Callable[[list[str]], list[list[float]]]

_SYNONYMS: dict[str, str] = {
    "ss": "stainless",
    "pk": "pack",
    "ct": "pack",
    "bx": "box",
    "cs": "case",
    "bdl": "bundle",
    "hd": "heavy duty",
    "med": "medium",
    "blk": "black",
    "asst": "assorted",
    "prog": "programmable",
    "comm": "commercial",
    "cyl": "cylinder",
    "ergo": "ergonomic",
    "gbe": "gigabit",
    "hy": "high yield",
    "pf": "powder free",
    "cls2": "class 2",
    "lvl": "level",
    "sm": "small",
    "ea": "each",
    "pr": "pair",
    "nyloc": "nylon lock",
    "borosil": "borosilicate",
    "cap": "capacitor",
    "ipa": "isopropyl alcohol",
    "1k": "1000",
    "1p": "single pole",
    "cordless": "wireless",
    "carton": "box",
    "eyewear": "glasses",
    "filter": "filtered",
    "kraft": "brown",
}

FUZZY_MATCH_THRESHOLD = Decimal("0.52")
FUZZY_UNCERTAIN_THRESHOLD = Decimal("0.38")
EMBEDDING_MATCH_THRESHOLD = Decimal("0.80")


@dataclass(frozen=True)
class LineMatchResult:
    po_line: POLine | None
    method: str  # exact_code | fuzzy | embedding | uncertain | unmatched
    confidence: Decimal


def normalize_code(code: str | None) -> str:
    if not code:
        return ""
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def normalize_description(text: str) -> str:
    lowered = text.lower()
    # Expand joined dimension/size tokens like m10x40 -> m10 40 and 100pk -> 100 pk
    lowered = re.sub(r"(?<=\d)x(?=\d)", " ", lowered)
    lowered = re.sub(r"(?<=\d)(?=[a-z])", " ", lowered)
    tokens = re.findall(r"[a-z0-9]+", lowered)
    expanded: list[str] = []
    for tok in tokens:
        if tok in {"of", "the", "a", "an", "and", "for", "with", "mm", "cm", "in", "ft", "yd"}:
            continue
        mapped = _SYNONYMS.get(tok, tok)
        for part in mapped.split():
            # Simple plural normalization (bolts -> bolt, washers -> washer)
            if len(part) > 3 and part.endswith("s") and not part.endswith("ss"):
                part = part[:-1]
            expanded.append(part)
    return " ".join(expanded)


def _fuzzy_score(left: str, right: str) -> Decimal:
    norm_l = normalize_description(left)
    norm_r = normalize_description(right)
    if not norm_l or not norm_r:
        return Decimal("0.0000")

    tokens_l = norm_l.split()
    tokens_r = norm_r.split()
    sorted_l = " ".join(sorted(set(tokens_l)))
    sorted_r = " ".join(sorted(set(tokens_r)))
    seq_ratio = SequenceMatcher(None, norm_l, norm_r).ratio()
    sort_ratio = SequenceMatcher(None, sorted_l, sorted_r).ratio()

    set_l = set(tokens_l)
    set_r = set(tokens_r)
    overlap = len(set_l & set_r)
    union = len(set_l | set_r) or 1
    jaccard = overlap / union
    # Token recall rewards concise abbreviations like "IPA 99% Reagent 4L"
    recall = overlap / (min(len(set_l), len(set_r)) or 1)

    blended = (0.20 * seq_ratio) + (0.30 * sort_ratio) + (0.20 * jaccard) + (0.30 * recall)
    return Decimal(str(blended)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> Decimal:
    if len(vec_a) != len(vec_b) or not vec_a:
        return Decimal("0.0000")
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return Decimal("0.0000")
    return Decimal(str(dot / (norm_a * norm_b))).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def match_invoice_line(
    inv_line: InvoiceLine,
    po_lines: list[POLine],
    embedding_fn: EmbeddingFn | None = None,
    po_embeddings: list[list[float]] | None = None,
) -> LineMatchResult:
    """Match a single invoice line against PO lines: exact code -> fuzzy text -> embeddings."""
    if not po_lines:
        return LineMatchResult(po_line=None, method="unmatched", confidence=Decimal("0.0000"))

    # 1. Exact normalized item code match
    inv_code = normalize_code(inv_line.item_code)
    if inv_code:
        for po_ln in po_lines:
            if normalize_code(po_ln.item_code) == inv_code:
                return LineMatchResult(po_line=po_ln, method="exact_code", confidence=Decimal("1.0000"))

    # 2. Fuzzy description match
    best_fuzzy: POLine | None = None
    best_fuzzy_score = Decimal("0.0000")
    for po_ln in po_lines:
        score = _fuzzy_score(inv_line.description, po_ln.description)
        if score > best_fuzzy_score:
            best_fuzzy_score = score
            best_fuzzy = po_ln

    if best_fuzzy is not None and best_fuzzy_score >= FUZZY_MATCH_THRESHOLD:
        return LineMatchResult(po_line=best_fuzzy, method="fuzzy", confidence=best_fuzzy_score)

    # 3. Optional semantic embedding match
    if embedding_fn is not None:
        if po_embeddings is None:
            vectors = embedding_fn([inv_line.description] + [ln.description for ln in po_lines])
            inv_vec, cand_vecs = vectors[0], vectors[1:]
        else:
            inv_vec = embedding_fn([inv_line.description])[0]
            cand_vecs = po_embeddings

        best_emb: POLine | None = None
        best_emb_score = Decimal("0.0000")
        for po_ln, cand_vec in zip(po_lines, cand_vecs):
            score = _cosine_similarity(inv_vec, cand_vec)
            if score > best_emb_score:
                best_emb_score = score
                best_emb = po_ln

        if best_emb is not None and best_emb_score >= EMBEDDING_MATCH_THRESHOLD:
            return LineMatchResult(po_line=best_emb, method="embedding", confidence=best_emb_score)
        if best_emb is not None and best_emb_score >= Decimal("0.6500"):
            return LineMatchResult(po_line=None, method="uncertain", confidence=best_emb_score)

    if best_fuzzy is not None and best_fuzzy_score >= FUZZY_UNCERTAIN_THRESHOLD:
        return LineMatchResult(po_line=None, method="uncertain", confidence=best_fuzzy_score)

    return LineMatchResult(po_line=None, method="unmatched", confidence=best_fuzzy_score)
