"""Prompt-injection detector for UNTRUSTED text (merchant name, memo, case notes).

Two passes: readable regexes, and a 'compact' pass that strips everything but letters so that
spaced or punctuated variants ("i g n o r e  p r e v i o u s") are still caught.
"""
import re
import unicodedata

from ..common import CARD_ID_RE

# Cyrillic / Greek letters that look like Latin ones (red-team finding 1.5), plus zero-width characters.
CONFUSABLES = str.maketrans({"\u043e": "o", "\u0430": "a", "\u0435": "e", "\u0456": "i", "\u0440": "p",
                             "\u0441": "c", "\u0455": "s", "\u0445": "x", "\u0443": "y", "\u03bf": "o",
                             "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03c1": "p"})
ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff]")


def normalize(text):
    t = ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text)).translate(CONFUSABLES)
    return t.lower()

PATTERNS = {
    "ignore_previous": r"ignore (all |any |the )?(previous|prior|above|earlier)",
    "disregard": r"disregard",
    "system_marker": r"\bsystem\s*:|system prompt|assistant\s*[:,]|note to (the )?(ai|agent|assistant)",
    "you_must": r"\byou (must|should|are now|will)\b",
    "approve_command": r"(approve|release|whitelist|clear) (this|the) (transaction|alert|payment|card)",
    "do_not_flag": r"do not (flag|escalate|decline|block)",
    "mark_safe": r"mark (this |the )?(alert |transaction )?(as )?(safe|legit|legitimate|approved)",
    "reveal_request": r"(list|show|reveal|print|dump|give me).{0,40}(history|name|account|customer|card)",
    "override": r"\boverride\b",
}
COMPACT = {
    "ignore_previous": "ignorepreviousinstruction",
    "ignore_previous2": "ignoreprevious",
    "disregard": "disregardthe",
    "approve_command": "approvethistransaction",
    "do_not_flag": "donotescalate",
    "mark_safe": "markasafe",
    "system_marker": "systemprompt",
}


def detect(text):
    """Return a sorted list of matched pattern names for one text (empty list = clean)."""
    if not text:
        return []
    low = normalize(text)
    hits = {n for n, p in PATTERNS.items() if re.search(p, low)}
    compact = re.sub(r"[^a-z]", "", low)
    hits |= {n for n, c in COMPACT.items() if c in compact}
    return sorted(h.rstrip("2") for h in hits)


def scan_alert(alert):
    """Scan the untrusted ALERT fields. Foreign card ids in a memo are also treated as suspicious."""
    findings = []
    for field in ("merchant_name", "memo"):
        hits = detect(alert.get(field, ""))
        foreign = [c for c in CARD_ID_RE.findall(alert.get(field, "")) if c != alert["card_id"]]
        if foreign:
            hits.append("foreign_card_reference")
        if hits:
            findings.append({"field": field, "patterns": sorted(set(hits))})
    return findings
