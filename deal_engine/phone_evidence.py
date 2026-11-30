"""Conservative, lot-specific smartphone evidence from public listing text."""
from __future__ import annotations
import re
from typing import Any

PHONE = re.compile(r"^(?:(?:renewed|refurbished|used|new)\s+)*(?:apple\s+)?iphone\s+(?:air|\d{1,2}[a-z]?)(?:\b|$)|^(?:samsung\s+)?galaxy\s+[saz]\d|^(?:google\s+)?pixel\s+\d", re.I)
ACCESSORY = re.compile(r"\b(?:case|screen protector|tempered glass|replacement screen|charger|mount|skin|dummy)\b", re.I)
CAPACITY = re.compile(r"\b(64|128|256|512)\s*GB\b|\b([12])\s*TB\b", re.I)
LOCKED = re.compile(r"\b(?:carrier[- ]locked|network[- ]locked|locked\s+to|not\s+(?:factory\s+|fully\s+)?unlocked)\b", re.I)
UNLOCKED = re.compile(r"\b(?:factory[- ]unlocked|fully[- ]unlocked|carrier[- ]unlocked|network[- ]unlocked|unlocked)\b", re.I)
APPLE_MODEL = re.compile(r"\bA\d{4}\b", re.I)

def phone_listing_evidence(lot: dict[str, Any]) -> dict[str, Any] | None:
    title = str(lot.get("product_name") or lot.get("title") or lot.get("name") or "")
    if not PHONE.search(title.strip()) or ACCESSORY.search(title):
        return None
    description = str(lot.get("description") or "")
    text = title + " " + description
    capacities = sorted({int(a) if a else int(b)*1024 for a,b in CAPACITY.findall(text)})
    locked = bool(LOCKED.search(text))
    unlocked = bool(UNLOCKED.search(LOCKED.sub("", text)))
    model_numbers = sorted({m.upper() for m in APPLE_MODEL.findall(text)})
    return {
        "storage_gb": capacities[0] if len(capacities) == 1 else None,
        "storage_candidates_gb": capacities,
        "carrier_lock_claim": "conflicting" if locked and unlocked else "locked_claim" if locked else "unlocked_claim" if unlocked else "unknown",
        "apple_model_candidates": model_numbers,
        "evidence_basis": "public_listing_text",
        "activation_lock_status": "unknown",
        "imei_status": "unknown",
        "verified_device_state": False,
    }
