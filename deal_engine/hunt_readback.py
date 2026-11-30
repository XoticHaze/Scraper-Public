"""Public, lossless per-hunt lot projection plus bounded connector-friendly previews."""
from __future__ import annotations
import json
import re
from pathlib import Path

PAGE_SIZE = 100
PREVIEW_SIZE = 12
URGENT_LIMIT = 100
FIELDS = ("lot_id", "inventory_id", "auction_number", "lot_number", "auction_location",
          "condition", "current_bid", "retail_price", "estimated_post_tax_total",
          "expected_closing_utc", "macbid_url", "unique_bidders", "verified_max_bid",
          "provisional_max_bid", "market_value_authoritative", "market_price_status",
          "model_number", "model", "upc", "asin", "phone_listing_evidence")

def project(catalog):
    profiles = {p["id"]: p for p in catalog["hunt_profiles"]}
    groups = {key: [] for key in profiles}
    rows = []
    for product in catalog["products"]:
        ids = sorted(set(product.get("hunt_ids") or []) & profiles.keys())
        if not ids:
            continue
        for lot in product["lots"]:
            row = {key: lot[key] for key in FIELDS if lot.get(key) is not None}
            row.update(name=lot.get("product_name") or lot.get("title") or product["name"], hunt_ids=ids,
                       identity=product["identity"])
            row["market_price_status"] = lot.get("market_price_status") or product.get("market_price_status") or "unverified"
            row["bid_ceiling"] = lot.get("verified_max_bid") if lot.get("market_value_authoritative") is True else lot.get("provisional_max_bid")
            row["ceiling_basis"] = "verified_market" if lot.get("market_value_authoritative") is True and row["bid_ceiling"] is not None else "provisional_stated_retail" if row["bid_ceiling"] is not None else "unknown"
            rows.append(row)
    rows.sort(key=lambda r: (float(r.get("expected_closing_utc") or float("inf")), str(r.get("macbid_url") or ""), str(r.get("lot_id") or "")))
    for row in rows:
        for key in row["hunt_ids"]:
            groups[key].append(row)
    return rows, groups

def publish(catalog, site: Path):
    rows, groups = project(catalog)
    root = site / "hunt-readback"
    root.mkdir(parents=True, exist_ok=True)
    meta = {"schema": "macbid-hunt-readback-v1", "generated_epoch_utc": catalog["generated_epoch_utc"],
            "inventory_source_epoch_utc": catalog.get("inventory_source_epoch_utc"),
            "degraded_inventory_source": catalog.get("degraded_inventory_source", False)}
    def write(path, obj):
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    manifest = {**meta, "unique_matched_lots": len(rows), "profiles": []}
    def emit(row):
        # Keep log receipts compact, avoiding raw descriptions or account state.
        return {k:v for k,v in row.items() if k != "phone_listing_evidence"}
    for key, matches in groups.items():
        if not re.fullmatch(r"[a-z0-9-]+", key):
            raise ValueError("invalid hunt profile id")
        pages = []
        for offset in range(0, len(matches), PAGE_SIZE):
            filename = f"{key}-{offset // PAGE_SIZE + 1:03d}.json"
            chunk = matches[offset:offset+PAGE_SIZE]
            write(root / filename, {**meta, "hunt_id": key, "total_lots": len(matches), "rows": chunk})
            pages.append(filename)
        entry = {"hunt_id": key, "matched_lots": len(matches), "pages": pages, "log_preview_count": min(PREVIEW_SIZE,len(matches))}
        manifest["profiles"].append(entry)
        print("HUNT_AGENT_PROFILE " + json.dumps(entry, sort_keys=True))
        for row in matches[:PREVIEW_SIZE]:
            print("HUNT_AGENT_LOT " + json.dumps({"profile":key, **emit(row)}, sort_keys=True))
    now = catalog["generated_epoch_utc"]
    urgent = [r for r in rows if now < float(r.get("expected_closing_utc") or 0) <= now + 3600]
    manifest["urgent_lots"] = len(urgent)
    manifest["urgent_log_count"] = min(URGENT_LIMIT, len(urgent))
    for row in urgent[:URGENT_LIMIT]:
        print("HUNT_AGENT_URGENT " + json.dumps(emit(row), sort_keys=True))
    write(root / "index.json", manifest)
    print("HUNT_AGENT_MANIFEST " + json.dumps({**meta,"profiles":len(groups),"unique_matched_lots":len(rows),"urgent_lots":len(urgent),"urgent_log_count":manifest["urgent_log_count"]}, sort_keys=True))
    return manifest
