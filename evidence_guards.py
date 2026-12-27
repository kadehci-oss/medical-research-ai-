"""Small guards added to medical-research-ai- by apply_patches.py.

B6  fill_date_range     NCBI ESearch needs mindate AND maxdate together.
B9  retraction_status   flag records PubMed marks as retracted.
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, Optional, Tuple

EARLIEST_YEAR = 1800


def fill_date_range(
    start_year: Optional[int], end_year: Optional[int], today_year: Optional[int] = None
) -> Optional[Tuple[str, str]]:
    """Both bounds for ESearch, or None when no year filter was requested.

    NCBI documents mindate and maxdate as a pair; sending one alone can leave
    the filter unapplied. A missing start becomes 1800, a missing end becomes
    the current year.
    """
    if start_year is None and end_year is None:
        return None
    current = today_year if today_year is not None else _dt.date.today().year
    low = int(start_year) if start_year is not None else EARLIEST_YEAR
    high = int(end_year) if end_year is not None else current
    if low > high:
        raise ValueError("Başlangıç yılı bitiş yılından büyük olamaz.")
    return str(low), str(high)


def retraction_status(article: Dict[str, Any]) -> str:
    """'retracted', 'retraction_notice' or 'none' from PubMed publication types."""
    types = []
    for key in ("publication_types", "pub_types"):
        values = (article or {}).get(key) or []
        types.extend([values] if isinstance(values, str) else values)
    lowered = {str(t).strip().lower() for t in types}
    if "retracted publication" in lowered:
        return "retracted"
    if "retraction of publication" in lowered:
        return "retraction_notice"
    return "none"


def filter_eligible_articles(articles, verification_results=None):
    """Return (eligible canonical records, exclusion details).

    Explicit negative status, invalid/mismatched PMID, retractions, or duplicates
    are never eligible. An explicit verification result list must cover each
    input in order. No-result legacy inputs are accepted only for callers that
    already trust the records; production entry points must supply verification.
    """
    if verification_results is not None and len(verification_results) != len(articles):
        raise ValueError("verification_results uzunluğu makale sayısıyla eşleşmelidir.")
    eligible, excluded, seen = [], [], set()
    for index, article in enumerate(articles):
        pmid = str(article.get("pmid") or "").strip()
        result = verification_results[index] if verification_results is not None else None
        reason = None
        canonical = dict(article)
        if not pmid.isascii() or not pmid.isdigit():
            reason = "invalid_pmid"
        elif article.get("verification_status") not in (None, "verified") or article.get("verified") is False or article.get("status") in ("rejected", "unverified"):
            reason = "source_unverified"
        elif retraction_status(article) != "none" or article.get("retraction_status") in ("retracted", "retraction_notice"):
            reason = "retracted_or_notice"
        elif verification_results is not None:
            if not isinstance(result, dict) or result.get("status") != "verified" or result.get("verified") is False:
                reason = "citation_unverified"
            elif result.get("pmid") is not None and str(result["pmid"]).strip() != pmid:
                reason = "verification_pmid_mismatch"
            elif "fetched_article" in result:
                fetched = result["fetched_article"]
                if not isinstance(fetched, dict) or fetched.get("valid") is False or str(fetched.get("pmid", "")).strip() != pmid:
                    reason = "canonical_pmid_mismatch"
                else:
                    # Never retain caller-provided clinical fields when a canonical
                    # record is available; downstream extraction recomputes them.
                    canonical = {k: v for k, v in fetched.items() if k != "valid"}
        if reason is None and (retraction_status(canonical) != "none" or canonical.get("retraction_status") in ("retracted", "retraction_notice")):
            reason = "retracted_or_notice"
        if reason is None and pmid in seen:
            reason = "duplicate_pmid"
        if reason:
            excluded.append({"pmid": pmid, "reason": reason, "index": index})
            continue
        canonical["pmid"] = pmid
        if verification_results is not None:
            canonical["verification_status"] = "verified"
        eligible.append(canonical)
        seen.add(pmid)
    return eligible, excluded
