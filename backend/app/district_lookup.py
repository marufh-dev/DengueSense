"""Resolve a district identifier given as UUID or name slug.

Audit fix (2026-12-28): ``/api/districts/dhaka`` returned 404 because
only UUIDs were accepted, even though human-readable slugs are the
natural URL form. UUIDs keep the exact single-row lookup; anything
else is treated as a slug of ``name_en`` (``dhaka``, ``coxs-bazar``,
``chapai-nawabganj``) and matched against the 64 district rows in
Python, so no DB schema/slug column is needed and the match always
follows the stored names. A few common alternate spellings
(Barisal/Barishal, Chittagong/Chattogram, ...) resolve either way.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Any

# Alternate spellings -> canonical slug. Applied to BOTH the stored
# name and the incoming identifier, so either spelling in the DB and
# either spelling in the URL resolve to the same district.
_SLUG_ALIASES = {
    "barisal": "barishal",
    "chittagong": "chattogram",
    "comilla": "cumilla",
    "jessore": "jashore",
    "bogra": "bogura",
    "cox-bazar": "coxs-bazar",
    "chapai-nawabganj": "chapainawabganj",
    "netrakona": "netrokona",
    "maulvibazar": "moulvibazar",
    "jhalakathi": "jhalokati",
    "jhenidah": "jhenaidah",
    "kishorganj": "kishoreganj",
}


def slugify_district_name(value: Any) -> str:
    """``Cox's Bazar`` -> ``coxs-bazar``; ``Dhaka`` -> ``dhaka``."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = text.replace("'", "").replace("\u2019", "")
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return _SLUG_ALIASES.get(slug, slug)


def is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def resolve_district(svc: Any, identifier: Any, fields: str) -> dict | None:
    """District row for a UUID or name slug, else None.

    ``fields`` must include ``id`` and ``name_en`` (slug matching needs
    the name; callers need the resolved UUID for downstream queries).
    """
    ident = str(identifier or "").strip()
    if not ident:
        return None
    if is_uuid(ident):
        res = (
            svc.table("districts").select(fields)
            .eq("id", ident).maybe_single().execute()
        )
        return res.data if res and isinstance(res.data, dict) else None
    slug = slugify_district_name(ident)
    if not slug:
        return None
    rows = svc.table("districts").select(fields).execute().data or []
    for row in rows:
        if isinstance(row, dict) and slugify_district_name(row.get("name_en")) == slug:
            return row
    return None
