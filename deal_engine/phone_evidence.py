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
    detail = lot.get("public_detail_evidence") or {}
    detail_text = str(detail.get("description") or "") if detail.get("identity_match") == "inventory_id_and_auction_lot" else ""
    text = title + " " + description + " " + detail_text
    capacities = sorted({int(a) if a else int(b)*1024 for a,b in CAPACITY.findall(text)})
    locked = bool(LOCKED.search(text))
    unlocked = bool(UNLOCKED.search(LOCKED.sub("", text)))
    model_numbers = sorted({m.upper() for m in APPLE_MODEL.findall(text)})
    return {
        "storage_gb": capacities[0] if len(capacities) == 1 else None,
        "storage_candidates_gb": capacities,
        "carrier_lock_claim": "conflicting" if locked and unlocked else "locked_claim" if locked else "unlocked_claim" if unlocked else "unknown",
        "apple_model_candidates": model_numbers,
        "evidence_basis": "public_listing_and_matched_detail" if detail_text else "public_listing_text",
        "activation_lock_status": "unknown",
        "imei_status": "unknown",
        "verified_device_state": False,
    }


DESCRIPTION_LIMIT = 8192
PHONE_READBACK_LIMIT = 120

def source_description(value: str) -> tuple[str, bool]:
    """Preserve public source wording, with a visible, bounded truncation flag."""
    clean = re.sub(r"\s+", " ", value).strip()
    return clean[:DESCRIPTION_LIMIT], len(clean) > DESCRIPTION_LIMIT


def listing_coverage(lots: list[dict[str, Any]]) -> dict[str, Any]:
    def counts(rows):
        return {
            "lots": len(rows),
            "description_present": sum(bool(str(r.get("description") or "").strip()) for r in rows),
            "description_truncated": sum(r.get("description_truncated") is True for r in rows),
            "model_present": sum(bool(r.get("model_number") or r.get("model")) for r in rows),
            "upc_or_asin_present": sum(bool(r.get("upc") or r.get("asin")) for r in rows),
        }
    phones = [r for r in lots if phone_listing_evidence(r) is not None]
    return {"all": counts(lots), "phones": counts(phones)}


def phone_readback_rows(lots: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Bounded public lot-level results, never account data or raw descriptions."""
    rows = []
    fields = ("product_name", "title", "name", "lot_id", "auction_number", "lot_number",
              "condition", "current_bid", "retail_price", "expected_closing_utc", "macbid_url",
              "model", "model_number", "upc", "asin", "estimated_post_tax_total")
    for lot in lots:
        evidence = phone_listing_evidence(lot)
        if evidence is None:
            continue
        row = {k: lot[k] for k in fields if lot.get(k) is not None}
        row["phone_listing_evidence"] = evidence
        row["description_present"] = bool(str(lot.get("description") or "").strip())
        row["description_truncated"] = lot.get("description_truncated")
        row["detail_collection_status"] = lot.get("detail_collection_status")
        row["detail_observed_epoch_utc"] = (lot.get("public_detail_evidence") or {}).get("observed_epoch_utc")
        rows.append(row)
    rows.sort(key=lambda r: (float(r.get("expected_closing_utc") or float("inf")), str(r.get("lot_id") or r.get("macbid_url") or "")))
    return rows[:PHONE_READBACK_LIMIT], len(rows)
