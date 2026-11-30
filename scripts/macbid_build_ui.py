from __future__ import annotations

import json
import shutil
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from deal_engine.compatibility import compatibility_allows_hunt, evaluate_compatibility
from deal_engine.grouping import product_identity
from deal_engine.phone_evidence import phone_listing_evidence
from deal_engine.model_evidence import match_model_evidence
from deal_engine.hunts import match_profiles
from deal_engine.hunt_readback import publish as publish_hunt_readback
from deal_engine.valuation import derive_market_valuation, summarize_market_value, compare_protected_offers, rebuild_market_views
from scripts.vehicle_price_history import build_and_write

REPORT = Path("results/macbid-deal-engine.json")
UI_SOURCE = Path("ui")
APP_ACTIONS = Path("app/actions.json")
APP_HUNTS = Path("app/hunts.json")
APP_FINDINGS = Path("app/research_findings.json")
APP_COMPATIBILITY = Path("app/compatibility_matrix.json")
APP_MARKET_VALUES = Path("app/market_values.json")
RUNTIME_MARKET_VALUES = Path("results/market-values.runtime.json")
SITE = Path("site")

LOT_FIELDS = (
    "lot_id",
    "id",
    "auction_number",
    "auction_id",
    "inventory_id",
    "auction_title",
    "lot_number",
    "auction_location",
    "product_name",
    "title",
    "name",
    "description",
    "description_truncated",
    "public_detail_evidence",
    "detail_collection_status",
    "brand",
    "manufacturer",
    "upc",
    "asin",
    "model",
    "model_number",
    "condition_name",
    "condition",
    "current_bid",
    "retail_price",
    "estimated_pre_tax_total",
    "estimated_sales_tax",
    "estimated_post_tax_total",
    "estimated_all_in_total",
    "sales_tax_rate",
    "stated_retail_discount_pct",
    "stated_retail_savings",
    "deal_score",
    "provisional_max_bid",
    "expected_close_date",
    "expected_closing_utc",
    "hours_until_close",
    "unique_bidders",
    "total_bids",
    "image_url",
    "stock_image_url",
    "macbid_url",
)

OPTIONAL_VERIFICATION_FIELDS = (
    "market_price_status",
    "verified_new_price",
    "realistic_open_box_value",
    "verified_discount_pct",
    "verified_savings",
    "verdict",
    "verified_max_bid",
    "max_bid",
    "current_new_average",
    "current_new_low",
    "current_new_high",
    "current_new_samples",
    "market_reference_value",
    "market_reference_basis",
    "market_value_confidence",
    "market_identity_confidence",
    "market_value_observed_at",
    "market_value_source_count",
    "allocation_ratio",
    "max_all_in",
    "market_value_age_days",
    "market_value_freshness",
    "market_value_authoritative",
    "protected_offer_cap_applied",
)


def compact_lot(lot: dict[str, Any]) -> dict[str, Any]:
    out = {key: lot.get(key) for key in LOT_FIELDS if lot.get(key) is not None}
    for key in OPTIONAL_VERIFICATION_FIELDS:
        if lot.get(key) is not None:
            out[key] = lot.get(key)
    evidence = phone_listing_evidence(lot)
    if evidence is not None:
        out["phone_listing_evidence"] = evidence
    return out


def product_metadata(lots: list[dict[str, Any]]) -> dict[str, Any]:
    best = max(lots, key=lambda row: float(row.get("deal_score") or -10_000))
    metadata = {
        "identity": product_identity(best),
        "name": best.get("product_name") or best.get("title") or best.get("name") or "Unnamed item",
        "brand": best.get("brand") or best.get("manufacturer"),
        "category": best.get("category") or "Uncategorized",
        "upc": best.get("upc"),
        "asin": best.get("asin"),
        "model": best.get("model_number") or best.get("model"),
        "image_url": best.get("image_url") or best.get("stock_image_url"),
        "retail_price": best.get("retail_price") or best.get("retail"),
        "lot_count": len(lots),
    }
    for key in OPTIONAL_VERIFICATION_FIELDS:
        value = next((row.get(key) for row in lots if row.get(key) is not None), None)
        if value is not None:
            metadata[key] = value
    return metadata


def main() -> int:
    data = json.loads(REPORT.read_text(encoding="utf-8"))
    scan = data.get("scan", {})
    policy = data.get("policy", {})
    final_epoch = int(scan.get("final_view_epoch_utc") or time.time())
    inventory = [
        lot
        for lot in data.get("inventory", [])
        if float(lot.get("expected_closing_utc") or 0) > final_epoch
    ]

    hunt_doc = json.loads(APP_HUNTS.read_text(encoding="utf-8")) if APP_HUNTS.exists() else {"profiles": []}
    profiles = hunt_doc.get("profiles") or []
    source_registry = json.loads(Path("config/marketplace_sources.json").read_text())
    admitted_sources = {s["id"]: s.get("comparator_authority", {}) for s in source_registry.get("sources", [])}
    profile_counts = {str(profile["id"]): 0 for profile in profiles}
    finding_doc = json.loads(APP_FINDINGS.read_text(encoding="utf-8")) if APP_FINDINGS.exists() else {"findings": []}
    finding_map = {
        str(row["identity"]): row
        for row in (finding_doc.get("findings") or [])
        if isinstance(row, dict) and row.get("identity")
    }
    compatibility_doc = (
        json.loads(APP_COMPATIBILITY.read_text(encoding="utf-8"))
        if APP_COMPATIBILITY.exists()
        else {"schema": "macbid-compatibility-matrix-v1", "capability_rules": [], "vendor_rules": [], "exact_overrides": []}
    )
    market_source = RUNTIME_MARKET_VALUES if RUNTIME_MARKET_VALUES.exists() else APP_MARKET_VALUES
    market_doc = json.loads(market_source.read_text(encoding="utf-8")) if market_source.exists() else {"valuations": []}
    market_defaults = market_doc.get("defaults") or {}
    market_map = {
        str(row["identity"]): row
        for row in (market_doc.get("valuations") or [])
        if isinstance(row, dict) and row.get("identity")
    }

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for lot in inventory:
        grouped[product_identity(lot)].append(lot)

    products: list[dict[str, Any]] = []
    for lots in grouped.values():
        lots.sort(key=lambda row: float(row.get("expected_closing_utc") or float("inf")))
        for lot in lots:
            for key in OPTIONAL_VERIFICATION_FIELDS:
                lot.pop(key, None)
        product = product_metadata(lots)

        model_evidence = match_model_evidence(product, finding_doc.get("model_evidence") or [])
        if model_evidence:
            product["model_evidence"] = model_evidence
        identity = str(product["identity"])
        valuation = market_map.get(identity)
        # Historical UPC-labelled ASINs and dedicated ASINs are the same exact token.
        prefix, _, token = identity.partition(":")
        if not valuation and prefix in {"upc", "asin"} and len(token) == 10 and token.startswith("B") and token.isalnum():
            alias = ("asin:" if prefix == "upc" else "upc:") + token
            valuation = market_map.get(alias)
        product["market_price_status"] = "unverified"
        for lot in lots:
            lot["market_price_status"] = "unverified"
        if valuation and str(valuation.get("status") or "").lower() == "verified_external":
            market_summary = summarize_market_value(valuation, as_of=time.strftime("%Y-%m-%d", time.gmtime(final_epoch)), fresh_days=int(market_defaults.get("fresh_days", 7)), stale_after_days=int(market_defaults.get("stale_after_days", 30)))
            product["market_value"] = market_summary
            specs = market_summary.get("specs") or {}
            for key, value in specs.items():
                if value is not None:
                    product[key] = value

            for lot in lots:
                derived = derive_market_valuation(
                    valuation,
                    condition=str(lot.get("condition") or ""),
                    current_all_in=lot.get("estimated_post_tax_total") or lot.get("estimated_all_in_total"),
                    premium_rate=float(policy.get("buyer_premium_rate", 0.15)),
                    lot_fee=float(policy.get("lot_fee", 3.0)),
                    sales_tax_rate=float(policy.get("sales_tax_rate", 0.0)),
                    default_allocation_ratio=float(market_defaults.get("default_allocation_ratio", 0.65)),
                    like_new_fallback_ratio=float(market_defaults.get("like_new_fallback_ratio", 0.80)),
                    open_box_fallback_ratio=float(market_defaults.get("open_box_fallback_ratio", 0.75)),
                    as_of=time.strftime("%Y-%m-%d", time.gmtime(final_epoch)),
                    fresh_days=int(market_defaults.get("fresh_days", 7)),
                    stale_after_days=int(market_defaults.get("stale_after_days", 30)),
                )
                # Remove stale values carried by fallback or a prior scan.
                for key, value in derived.items():
                    if value is None:
                        lot.pop(key, None)
                    else:
                        lot[key] = value

            current_new = market_summary.get("current_new") or {}
            representative = lots[0] if lots else {}
            product["market_price_status"] = representative.get("market_price_status", "stale_external")
            product["market_value_age_days"] = representative.get("market_value_age_days")
            product["market_value_freshness"] = representative.get("market_value_freshness")
            product["market_value_authoritative"] = representative.get("market_value_authoritative", False)
            product["verified_new_price"] = current_new.get("median")
            product["current_new_average"] = current_new.get("average")
            product["current_new_low"] = current_new.get("low")
            product["current_new_high"] = current_new.get("high")
            product["current_new_samples"] = current_new.get("samples")
            product["market_value_confidence"] = market_summary.get("price_confidence")
            product["market_identity_confidence"] = market_summary.get("identity_confidence")
            product["market_value_observed_at"] = market_summary.get("observed_at")
            product["market_value_source_count"] = market_summary.get("current_source_count")
            secondary = market_summary.get("open_box_used") or {}
            if secondary.get("median") is not None:
                product["realistic_open_box_value"] = secondary.get("median")
            elif current_new.get("median") is not None:
                product["realistic_open_box_value"] = round(
                    float(current_new["median"]) * float(market_defaults.get("open_box_fallback_ratio", 0.75)),
                    2,
                )

        protected = compare_protected_offers(product, market_doc.get("protected_offers") or [],
            as_of=time.strftime("%Y-%m-%d", time.gmtime(final_epoch)), as_of_epoch=final_epoch,
            admitted_sources=admitted_sources,
            sales_tax_rate=float(policy.get("sales_tax_rate", 0.0)),
            premium_rate=float(policy.get("buyer_premium_rate", 0.15)),
            lot_fee=float(policy.get("lot_fee", 3.0)))
        if protected["offers"]:
            product["protected_offer_comparison"] = protected
        if protected["best_protected_offer"]:
            for lot in lots:
                if lot.get("market_value_authoritative") and lot.get("max_all_in") is not None:
                    lot["max_all_in"] = min(lot["max_all_in"], protected["max_auction_all_in"])
                    lot["verified_max_bid"] = min(lot["verified_max_bid"], protected["max_auction_hammer"])
                    lot["max_bid"] = lot["verified_max_bid"]
                    lot["protected_offer_cap_applied"] = True

        best_value_lot = max(
            lots,
            key=lambda row: (
                1 if row.get("market_price_status") == "verified_external" else 0,
                float(row.get("verified_discount_pct") or -10_000),
                float(row.get("deal_score") or -10_000),
            ),
        )
        compatibility = evaluate_compatibility(
            compatibility_doc,
            product,
            best_value_lot,
            target="haos",
        )
        product["compatibility"] = compatibility

        matches = match_profiles(profiles, product, best_value_lot)
        if matches:
            gated_out = {
                profile_id
                for profile_id, match in matches.items()
                if not compatibility_allows_hunt(compatibility, match.get("compatibility_gate"))
            }
            if gated_out:
                matches = {
                    profile_id: match
                    for profile_id, match in matches.items()
                    if profile_id not in gated_out
                }
                product["compatibility_suppressed_hunts"] = sorted(gated_out)

        # Model/market research is allowed to narrow semantic discovery. This is
        # deliberately one-way: a research note can suppress a disproven match,
        # but cannot silently manufacture a new hunt match.
        finding = finding_map.get(str(product["identity"]))
        suppressed = set(finding.get("suppress_hunts") or []) if finding else set()
        if suppressed:
            matches = {profile_id: match for profile_id, match in matches.items() if profile_id not in suppressed}
            product["research_suppressed_hunts"] = sorted(suppressed)

        if matches:
            product["hunt_matches"] = matches
            product["hunt_ids"] = list(matches)
            wattages = [
                float(match["rated_wattage"])
                for match in matches.values()
                if match.get("rated_wattage") is not None
            ]
            if wattages:
                product["rated_wattage"] = max(wattages)
            for profile_id in matches:
                profile_counts[profile_id] = profile_counts.get(profile_id, 0) + 1
        for row in lots:
            row["product_identity"] = product["identity"]
            row["hunt_ids"] = list(product.get("hunt_ids") or [])
        product["lots"] = [compact_lot(row) for row in lots]
        products.append(product)

    products.sort(
        key=lambda product: min(
            float(lot.get("expected_closing_utc") or float("inf")) for lot in product["lots"]
        )
    )

    # Discovery is distinct from buyer qualification: research every unfamiliar
    # model even when the confirmed-feed profile deliberately refuses it.
    ice_discovery = next((p for p in profiles if p["id"] == "ice-makers"), None)
    ice_research_queue = []
    if ice_discovery:
        discovery = {**ice_discovery, "requires_confirmed_direct_feed": False}
        for product in products:
            evidence = product.get("model_evidence") or {}
            if evidence.get("status") in {"DIRECT FEED DOCUMENTED", "MANUAL FILL DOCUMENTED",
                                           "COMMERCIAL DIRECT FEED DOCUMENTED", "NO DIRECT FEED EVIDENCE"}:
                continue
            if not any(match_profiles([discovery], product, lot) for lot in product["lots"]):
                continue
            lots = [lot for lot in product["lots"]
                    if float(lot.get("expected_closing_utc") or 0) > max(final_epoch, time.time())]
            if not lots:
                continue
            next_lot = min(lots, key=lambda lot: float(lot["expected_closing_utc"]))
            terms = [str(product.get(k) or "").strip() for k in ("brand", "model", "upc")]
            if not any(terms):
                terms = [product["name"]]
            ice_research_queue.append({
                "identity": product["identity"], "name": product["name"],
                "brand": product.get("brand"), "model": product.get("model"),
                "upc": product.get("upc"), "next_close_utc": next_lot["expected_closing_utc"],
                "active_lot_count": len(lots), "lot_url": next_lot.get("macbid_url"),
                "status": evidence.get("status", "UNRESEARCHED"),
                "sources": evidence.get("sources", []),
                "research_query": " ".join(filter(None, terms)) + " ice maker manufacturer manual automatic water inlet",
                "purchase_eligible": False,
            })
        ice_research_queue.sort(key=lambda row: (float(row["next_close_utc"]), row["identity"]))
    ice_research = {"schema": "macbid-ice-feed-research-queue-v1",
                    "source_scan_epoch_utc": scan.get("inventory_source_epoch_utc") or scan.get("scan_epoch_utc"),
                    "pending_count": len(ice_research_queue), "items": ice_research_queue}

    public_profiles = []
    for profile in profiles:
        public_profiles.append(
            {
                "id": profile["id"],
                "label": profile["label"],
                "kind": profile.get("kind", "semantic"),
                "verification": profile.get("verification") or [],
                "compatibility_gate": profile.get("compatibility_gate"),
                "count": profile_counts.get(str(profile["id"]), 0),
                "market_coverage": {status: sum(str(profile["id"]) in (product.get("hunt_ids") or []) and product.get("market_price_status") == status for product in products) for status in ("verified_external", "stale_external", "unverified")},
            }
        )

    catalog = {
        "schema": "macbid-hunt-ui-v1",
        "generated_epoch_utc": int(time.time()),
        "source_scan_epoch_utc": scan.get("scan_epoch_utc"),
        "inventory_source_epoch_utc": scan.get("inventory_source_epoch_utc") or scan.get("scan_epoch_utc"),
        "degraded_inventory_source": bool(scan.get("degraded_inventory_source", False)),
        "listing_field_coverage": scan.get("listing_field_coverage"),
        "active_detail_collection": scan.get("active_detail_collection"),
        "inventory_contract_source": scan.get("contract_source"),
        "fallback_catalog_age_seconds": scan.get("fallback_catalog_age_seconds"),
        "locations": policy.get("locations", []),
        "buyer_premium_rate": policy.get("buyer_premium_rate", 0.15),
        "lot_fee": policy.get("lot_fee", 3.0),
        "sales_tax_rate": policy.get("sales_tax_rate", 0.0),
        "sales_tax_scope": policy.get("sales_tax_scope"),
        "minimum_stated_retail": policy.get("minimum_stated_retail"),
        "product_count": len(products),
        "lot_count": len(inventory),
        "hunt_profiles": public_profiles,
        "model_watch_evidence": finding_doc.get("model_evidence") or [],
        "market_value_count": sum(1 for product in products if product.get("market_price_status") == "verified_external"),
        "stale_market_value_count": sum(1 for product in products if product.get("market_price_status") == "stale_external"),
        "unverified_market_value_count": sum(1 for product in products if product.get("market_price_status") == "unverified"),
        "market_enrichment": market_doc.get("runtime_enrichment") or {},
        "market_values_updated_at": market_doc.get("updated_at"),
        "market_value_authority": market_defaults.get("authority"),
        "compatibility_matrix_version": compatibility_doc.get("version"),
        "compatibility_counts": {
            status: sum(
                1
                for product in products
                if (product.get("compatibility") or {}).get("status") == status
            )
            for status in ("verified", "verified_with_requirements", "variant_required", "candidate", "unknown", "ruled_out")
        },
        "products": products,
    }

    if SITE.exists():
        shutil.rmtree(SITE)
    shutil.copytree(UI_SOURCE, SITE)
    # The vehicle finder lives at the existing /vehicles.html route. Its
    # committed fallback has no production inventory; preserve that truth but
    # populate useful manual discovery/source links from the canonical config.
    vehicle_cfg_path = Path("config/vehicle_hunt.json")
    vehicle_page_catalog = SITE / "vehicle_catalog.json"
    if vehicle_cfg_path.exists() and vehicle_page_catalog.exists():
        vehicle_cfg = json.loads(vehicle_cfg_path.read_text(encoding="utf-8"))
        vehicle_doc = json.loads(vehicle_page_catalog.read_text(encoding="utf-8"))
        vehicle_sources = vehicle_cfg.get("source") or {}
        safe_source_fields = ("id", "name", "location", "inventory_url")
        if not vehicle_doc.get("source_registry"):
            vehicle_doc["source_registry"] = [
                {key: dealer[key] for key in safe_source_fields if key in dealer}
                for dealer in [
                    *(vehicle_sources.get("local_dealers") or []),
                    *(vehicle_sources.get("nearby_dealers") or []),
                ]
                if str(dealer.get("inventory_url") or "").startswith("https://")
            ]
        if not vehicle_doc.get("discovery_routes"):
            vehicle_doc["discovery_routes"] = [
                {key: route[key] for key in ("id", "label", "url", "warning") if key in route}
                for route in (vehicle_sources.get("discovery_routes") or [])
                if str(route.get("url") or "").startswith("https://")
            ]
        vehicle_doc["discovery_links_are_live_listings"] = False
        compact_vehicle = json.dumps(vehicle_doc, separators=(",", ":"), ensure_ascii=False)
        vehicle_page_catalog.write_text(compact_vehicle, encoding="utf-8")
        (SITE / "vehicle_catalog.js").write_text(
            "window.VEHICLE_CATALOG=" + compact_vehicle + ";\n",
            encoding="utf-8",
        )
        # Retain actual VIN+scan observations across Pages artifact deployments.
        # This separate data file is not a synthetic price index.
        history_doc = build_and_write(
            vehicle_page_catalog, SITE / "vehicle_price_history.json",
            Path("results/vehicle-previous.json")
        )
        (SITE / "vehicle_price_history.js").write_text(
            "window.VEHICLE_PRICE_HISTORY=" + json.dumps(
                history_doc, separators=(",", ":"), ensure_ascii=False
            ) + ";\n",
            encoding="utf-8",
        )
        print(
            f"UI_VEHICLE_COVERAGE inventory={len(vehicle_doc.get('vehicles') or [])} "
            f"manual_routes={len(vehicle_doc['discovery_routes'])} "
            f"dealers={len(vehicle_doc['source_registry'])}"
        )
    compact_json = json.dumps(catalog, separators=(",", ":"), ensure_ascii=False)
    (SITE / "catalog.json").write_text(compact_json, encoding="utf-8")
    publish_hunt_readback(catalog, SITE)
    (SITE / "ice-feed-research-queue.json").write_text(json.dumps(ice_research, indent=2) + "\n", encoding="utf-8")
    (SITE / "catalog.js").write_text(
        "window.MACBID_CATALOG=" + compact_json + ";\n",
        encoding="utf-8",
    )
    if APP_ACTIONS.exists():
        actions = json.loads(APP_ACTIONS.read_text(encoding="utf-8"))
        (SITE / "actions.json").write_text(
            json.dumps(actions, separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )
    if APP_HUNTS.exists():
        (SITE / "hunt-profiles.json").write_text(
            json.dumps(hunt_doc, separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )
    if APP_COMPATIBILITY.exists():
        (SITE / "compatibility-matrix.json").write_text(
            json.dumps(compatibility_doc, separators=(",", ":"), ensure_ascii=False),
            encoding="utf-8",
        )
    if market_source.exists():
        compact_market = json.dumps(market_doc, separators=(",", ":"), ensure_ascii=False)
        (SITE / "market-values.json").write_text(compact_market, encoding="utf-8")
    if APP_FINDINGS.exists():
        compact_findings = json.dumps(finding_doc, separators=(",", ":"), ensure_ascii=False)
        (SITE / "research-findings.json").write_text(compact_findings, encoding="utf-8")
        (SITE / "research-findings.js").write_text(
            "window.MACBID_RESEARCH_FINDINGS=" + compact_findings + ";\n",
            encoding="utf-8",
        )
    # Optional first-party storefront source. Never treat it as HiBid auction
    # inventory or block MAC.BID publication if the independent source is down.
    store_path = Path("results/paotexas-store.json")
    if store_path.exists():
        store_doc = json.loads(store_path.read_text(encoding="utf-8"))
        if (store_doc.get("schema") == "scraper-storefront-catalog-v1"
                and store_doc.get("source_type") == "buy_it_now_not_hibid_auction"
                and store_doc.get("product_count", 0) > 0):
            (SITE / "paotexas-catalog.json").write_text(
                json.dumps(store_doc, separators=(",", ":"), ensure_ascii=False),
                encoding="utf-8",
            )
            print(f"UI_PAOTEXAS_FIXED_PRICE_ITEMS={store_doc['product_count']}")
        else:
            print("UI_PAOTEXAS=INVALID_SOURCE_SNAPSHOT_NOT_PUBLISHED")
    else:
        print("UI_PAOTEXAS=NO_SOURCE_SNAPSHOT")
    # Separate marketplace-source directory. Registry records are public and
    # DO NOT imply that live collecting, credentials or authenticated feeds exist.
    source_registry_path = Path("config/marketplace_sources.json")
    if source_registry_path.exists():
        source_registry = json.loads(source_registry_path.read_text(encoding="utf-8"))
        public_keys = ("id", "name", "kind", "priority", "adapter", "access",
                       "next_step", "url", "collector_enabled")
        sources = [{key: item[key] for key in public_keys if key in item}
                   for item in (source_registry.get("sources") or [])
                   if isinstance(item, dict) and str(item.get("url") or "").startswith("https://")]
        directory = {"schema": "scraper-marketplace-directory-v1", "sources": sources}
        (SITE / "marketplace-sources.json").write_text(
            json.dumps(directory, separators=(",", ":"), ensure_ascii=False), encoding="utf-8"
        )
        print(f"UI_MARKETPLACE_SOURCES={len(sources)}")

    # Independent optional GSA source. Never present invalid or expired data.
    # The demo API key is excluded from this scheduled publication path.
    gsa_path = Path("results/gsa-auctions.json")
    if gsa_path.exists():
        try:
            from deal_engine.marketplace.gsa import validate_gsa_catalog
            gsa_doc = json.loads(gsa_path.read_text(encoding="utf-8"))
            if validate_gsa_catalog(gsa_doc):
                (SITE / "gsa-auctions.json").write_text(
                    json.dumps(gsa_doc, separators=(",", ":"), ensure_ascii=False),
                    encoding="utf-8",
                )
                print(f"UI_GSA_VERIFIED_AUCTIONS={len(gsa_doc['auctions'])}")
            else:
                print("UI_GSA=STALE_OR_INVALID_NOT_PUBLISHED")
        except (ValueError, TypeError, KeyError, OSError):
            print("UI_GSA=INVALID_NOT_PUBLISHED")
    else:
        print("UI_GSA=SOURCE_NOT_PROVIDED")

    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    # The uploaded scan report is the same enriched inventory used in the UI.
    rebuild_market_views(data, active_inventory=inventory)
    data["market_publication"]["runtime_enrichment"] = market_doc.get("runtime_enrichment") or {}
    data["ice_feed_research_queue"] = ice_research
    REPORT.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(f"UI_PRODUCTS={len(products)}")
    print(f"UI_LOTS={len(inventory)}")
    print(f"UI_HUNT_PROFILES={len(public_profiles)}")
    print(f"UI_RESEARCH_CORRECTIONS={sum(bool(p.get('research_suppressed_hunts')) for p in products)}")
    print(f"UI_SALES_TAX_RATE={catalog['sales_tax_rate']}")
    for profile in public_profiles:
        print(f"UI_HUNT {profile['id']}={profile['count']}")
    print(f"UI_ACTION_MANIFEST={'yes' if APP_ACTIONS.exists() else 'no'}")
    print(f"UI_RESEARCH_FINDINGS={'yes' if APP_FINDINGS.exists() else 'no'}")
    print(f"UI_COMPATIBILITY_COUNTS={json.dumps(catalog['compatibility_counts'], sort_keys=True)}")
    print(f"UI_MARKET_VALUES={catalog['market_value_count']}")
    print(f"UI_STALE_MARKET_VALUES={catalog['stale_market_value_count']}")
    print(f"UI_MARKET_VALUES_UPDATED_AT={catalog['market_values_updated_at']}")
    print(f"UI_MARKET_VALUES_SOURCE={market_source}")
    runtime_enrichment = market_doc.get("runtime_enrichment") or {}
    print(f"UI_MARKET_ENRICH promoted={runtime_enrichment.get('promoted', 0)} refreshed={runtime_enrichment.get('refreshed', 0)} searches={runtime_enrichment.get('provider_searches', 0)}")
    print(f"UI_OUTPUT={SITE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
