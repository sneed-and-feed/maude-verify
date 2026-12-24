"""High-entropy narrative normalization and clone fingerprinting for INV-CLONE."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

_RE_WS = re.compile(r"\s+")
_RE_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")

# Known MAUDE boilerplate phrases that must never trigger clone alarms on their own
_BOILERPLATE_SUBSTRINGS: tuple[str, ...] = (
    "no additional information",
    "not available for evaluation",
    "device was not returned",
    "the event is being reported out of an abundance of caution",
    "this report is being submitted retrospectively",
    "manufacturer has not received the device",
    "no patient injury reported",
    "no further information is available",
    # 21 CFR 803.52(f)(11)(iii) preventive-maintenance / servicing boilerplate (DK-27/DK-29)
    "per 803 52 f 11 iii",
    "21 cfr 803 52 f 11 iii",
    "planned preventive maintenance or recall remediation service event",
    "there was no reported patient involvement",
    "routine preventive maintenance",
)

_BRAND_SYNONYMS: dict[str, str] = {
    "UNK": "UNKNOWN",
    "N/A": "UNKNOWN",
    "NA": "UNKNOWN",
}

MIN_NARRATIVE_CHARS = 180
MIN_UNIQUE_TOKENS = 22
MIN_SHANNON_ENTROPY = 3.6


def normalize_narrative(text: str | None) -> str:
    """Normalize a MAUDE mdr_text narrative for deterministic hashing."""
    if not text:
        return ""
    low = text.lower()
    cleaned = _RE_NON_ALNUM.sub(" ", low)
    return _RE_WS.sub(" ", cleaned).strip()


def shannon_char_entropy(text: str) -> float:
    """Compute character-level Shannon entropy in bits."""
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())


def is_high_entropy_narrative(norm_text: str) -> bool:
    """Return True iff normalized narrative passes anti-boilerplate entropy guards."""
    if len(norm_text) < MIN_NARRATIVE_CHARS:
        return False
    tokens = norm_text.split()
    unique_tokens = set(tokens)
    if len(unique_tokens) < MIN_UNIQUE_TOKENS:
        return False
    # Reject repetitive filler strings ("a b c " * 40)
    if len(unique_tokens) / max(len(tokens), 1) < 0.25:
        return False
    if shannon_char_entropy(norm_text) < MIN_SHANNON_ENTROPY:
        return False
    # Reject 21 CFR 803.52(f)(11)(iii) servicing remediation boilerplate directly (DK-27/DK-29)
    if (
        "803 52 f 11 iii" in norm_text
        or "planned preventive maintenance or recall remediation service event" in norm_text
    ):
        return False
    # Reject narratives that are overwhelmingly boilerplate
    stripped = norm_text
    for phrase in _BOILERPLATE_SUBSTRINGS:
        stripped = stripped.replace(phrase, "")
    stripped = _RE_WS.sub(" ", stripped).strip()
    if len(stripped) < 120:
        return False
    return True


def is_summary_report(
    summary_report_flag: str | None,
    noe_summarized: int | str | None,
) -> bool:
    """Detect ASR / VMSR summary reports that legitimately aggregate multiple events."""
    if summary_report_flag and summary_report_flag.strip().upper() == "Y":
        return True
    if noe_summarized is not None:
        s = str(noe_summarized).strip()
        if s.isdigit() and int(s) > 1:
            return True
    return False


def compute_clone_fingerprint(
    *,
    manufacturer_name: str | None,
    brand_name: str | None,
    date_of_event: str | None,
    lot_or_model: str | None,
    narrative: str | None,
    summary_report_flag: str | None = None,
    noe_summarized: int | str | None = None,
    device_date_of_manufacturer: str | None = None,
    udi_di: str | None = None,
    product_problems: str | None = None,
) -> tuple[str | None, str | None]:
    """Compute (narrative_hash, composite_clone_key) or (None, None) if guarded out.

    Pre-guards:
      - Excludes ASR / VMSR summary reports (summary_report_flag == 'Y' or noe_summarized > 1).
      - Excludes short / low-entropy / boilerplate / 21 CFR 803.52(f)(11)(iii) servicing narratives.
      - Normalizes brand synonyms ('UNK' -> 'UNKNOWN') to prevent clone-cluster fragmentation (DK-25).
      - Incorporates optional unit-distinguishing fields (device_date_of_manufacturer, udi_di,
        product_problems) when present so distinct serviced hardware units are not conflated (DK-27/29).
      - Requires non-empty manufacturer_name and date_of_event.
    """
    if is_summary_report(summary_report_flag, noe_summarized):
        return None, None

    norm = normalize_narrative(narrative)
    if not is_high_entropy_narrative(norm):
        return None, None

    mfr = (manufacturer_name or "").strip().upper()
    raw_brand = (brand_name or "").strip().upper()
    brand = _BRAND_SYNONYMS.get(raw_brand, raw_brand)
    doe = (date_of_event or "").strip()
    lm = (lot_or_model or "").strip().upper()
    if not mfr or not doe:
        return None, None

    narr_hash = hashlib.blake2b(norm.encode("utf-8"), digest_size=12).hexdigest()
    parts = [mfr, brand, doe, lm, narr_hash]
    dom = (device_date_of_manufacturer or "").strip()
    udi = (udi_di or "").strip().upper()
    pprob = (product_problems or "").strip().upper()
    if dom or udi or pprob:
        parts.extend([dom, udi, pprob])
    comp_raw = "|".join(parts)
    comp_hash = hashlib.blake2b(comp_raw.encode("utf-8"), digest_size=12).hexdigest()
    return narr_hash, comp_hash
