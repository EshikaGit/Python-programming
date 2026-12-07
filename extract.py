"""Pull candidate numbers out of abstracts (cheap, scripted, reproducible).

    viability : percentages in sentences that mention cell *viab*ility    ("viability above 90 %")
    capacity  : mAh, mAh/g, mAh/cm2, uAh/cm2 ... in sentences about *capacity*

Every hit keeps its sentence as provenance and any qualifier written before the number
(">", "<", "~"), because "viability > 90 %" and "viability of 90 %" are different claims.
These are CANDIDATES for screening papers; ground-truth rows come from reading the paper
(data/curated/measurements.csv).
"""

import re

# Sentence boundary: after . ! ? when the next sentence starts with a capital, digit, ( or [.
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")

_QUAL = (r"[<>≥≤~≈]|above|over|exceed\w*|more than|less than|below|under|"
         r"about|approximately|around|nearly|up to")
_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"

_PCT = re.compile(rf"(?<![\w.])(?:(?P<q>{_QUAL})\s*)?(?P<val>{_NUM})\s*%", re.I)
_CAP = re.compile(
    rf"(?<![\w.])(?:(?P<q>{_QUAL})\s*)?(?P<val>{_NUM})\s*(?P<unit>mAh|[µμu]Ah|Ah)"
    r"(?:\s*/\s*(?P<d1>g|cm2|cm²)|[\s·⋅]*(?P<d2>g|cm)\s*[-−–⁻]\s*(?P<e>[12¹²]))?",
    re.I,
)

# A "viability" sentence often holds other percentages ("capacity retention was 80% and cell
# viability remained 90%").  Split it into clauses and drop percentages from clauses that talk
# about something else.  Clauses that name neither are kept so lists ("95%, 92% and 90%") survive.
_CLAUSE = re.compile(r";|,|\band\b|\bwhile\b|\bwhereas\b|\bbut\b", re.I)
_NOT_VIABILITY = ("capacit", "retention", "efficiency", "coulombic", "porosity", "yield",
                  "conversion", "swelling", "degrad", "weight", "mass loss", "humidity", "strain",
                  "elongation", "wt")

_QMAP = {">": ">", "≥": ">", "above": ">", "over": ">", "more than": ">",
         "<": "<", "≤": "<", "below": "<", "under": "<", "less than": "<", "up to": "<",
         "~": "~", "≈": "~", "about": "~", "approximately": "~", "around": "~", "nearly": "~"}


def _qualifier(q: str | None) -> str:
    """Normalise the word/symbol written before a number to '>', '<', '~' or ''."""
    if not q:
        return ""
    q = q.lower()
    return ">" if q.startswith("exceed") else _QMAP.get(q, "")


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _capacity_unit(m: re.Match) -> str:
    unit = {"mah": "mAh", "ah": "Ah"}.get(m["unit"].lower(), "µAh")
    den = m["d1"] or m["d2"]
    if not den:
        return unit
    den = den.lower().replace("²", "2")
    if den == "cm":                       # "mAh cm-2" -> area-normalised
        den = "cm2" if m["e"] in ("2", "²") else "cm"
    return f"{unit}/{den}"


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text) if s.strip()]


def extract_mentions(abstract: str | None) -> list[dict]:
    """Return [{kind, value, unit, qualifier, sentence}] in reading order."""
    out = []
    for sent in split_sentences(abstract or ""):
        low = sent.lower()
        seen = set()
        if "viab" in low:
            for clause in _CLAUSE.split(sent):
                cl = clause.lower()
                if "viab" not in cl and any(w in cl for w in _NOT_VIABILITY):
                    continue
                for m in _PCT.finditer(clause):
                    v, q = _num(m["val"]), _qualifier(m["q"])
                    if 0 <= v <= 150 and (v, q) not in seen:
                        seen.add((v, q))
                        out.append({"kind": "viability", "value": v, "unit": "%",
                                    "qualifier": q, "sentence": sent})
        if "capacit" in low:
            for m in _CAP.finditer(sent):
                out.append({"kind": "capacity", "value": _num(m["val"]),
                            "unit": _capacity_unit(m), "qualifier": _qualifier(m["q"]),
                            "sentence": sent})
    return out
