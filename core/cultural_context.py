"""Conservative regional and cultural-context helpers."""

from __future__ import annotations

import re
import unicodedata


REGIONS = {
    "india": {"india", "hindi", "urdu", "bengali", "tamil", "telugu", "marathi", "gujarati", "punjabi"},
    "south asia": {"india", "pakistan", "bangladesh", "sri lanka", "nepal"},
    "east asia": {"china", "japan", "korea", "taiwan", "vietnam"},
    "middle east": {"arab", "arabic", "turkey", "turkish", "iran", "persian", "iraq"},
    "western": {"english", "american", "british", "french", "german", "spanish"},
}


def detect_cultural_context(text: str) -> dict:
    normalized = unicodedata.normalize("NFKC", str(text or "")).casefold()
    matches = []
    for region, terms in REGIONS.items():
        if any(re.search(rf"\b{re.escape(term)}\b", normalized) for term in terms):
            matches.append(region)
    return {
        "region_hints": sorted(set(matches)),
        "notes": (
            "Use respectful, context-specific language. Verify local customs and "
            "current facts instead of relying on stereotypes."
            if matches
            else "No explicit regional context detected; ask for location if needed."
        ),
    }
