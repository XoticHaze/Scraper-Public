from deal_engine.catalog_fallback import (
    catalog_age_seconds,
    fallback_catalog_is_usable,
    inventory_from_ui_catalog,
)


def catalog():
    return {
        "schema": "macbid-hunt-ui-v1",
        "generated_epoch_utc": 1000,
        "products": [
            {
                "name": "800W Solar Panel",
                "brand": "Example",
                "category": "Solar",
                "upc": "B0EXAMPLE1",
                "model": "PV800",
                "retail_price": 799,
                "image_url": "https://example.test/panel.jpg",
                "lots": [
                    {
                        "lot_id": "open",
                        "condition": "LIKE NEW",
                        "current_bid": 10,
                        "expected_closing_utc": 2000,
                    },
                    {
                        "lot_id": "closed",
                        "condition": "OPEN BOX",
                        "current_bid": 5,
                        "expected_closing_utc": 900,
                    },
                ],
            }
        ],
    }


def test_catalog_age_uses_published_generation_time():
    assert catalog_age_seconds(catalog(), 1120) == 120


def test_fallback_rehydrates_product_identity_fields_and_drops_closed_lots():
    rows = inventory_from_ui_catalog(catalog(), now_epoch=1100)
    assert len(rows) == 1
    assert rows[0]["lot_id"] == "open"
    assert rows[0]["product_name"] == "800W Solar Panel"
    assert rows[0]["upc"] == "B0EXAMPLE1"
    assert rows[0]["retail_price"] == 799


def test_recent_catalog_is_usable_but_old_catalog_is_rejected():
    assert fallback_catalog_is_usable(
        catalog(), now_epoch=1100, max_age_seconds=3600
    ) == (True, 100)
    assert fallback_catalog_is_usable(
        catalog(), now_epoch=5000, max_age_seconds=3600
    ) == (False, 4000)


def test_wrong_schema_is_not_usable():
    bad = catalog()
    bad["schema"] = "other"
    assert fallback_catalog_is_usable(
        bad, now_epoch=1100, max_age_seconds=3600
    )[0] is False


def test_phone_listing_evidence_is_conservative():
    from deal_engine.phone_evidence import phone_listing_evidence
    a = phone_listing_evidence({"product_name": "Apple iPhone Air", "description": "256GB factory unlocked A3260"})
    assert a["storage_gb"] == 256
    assert a["carrier_lock_claim"] == "unlocked_claim"
    assert a["apple_model_candidates"] == ["A3260"]
    assert a["verified_device_state"] is False
    assert a["imei_status"] == "unknown"
    b = phone_listing_evidence({"product_name": "iPhone Air", "description": "128 GB or 256 GB, not unlocked"})
    assert b["storage_gb"] is None
    assert b["carrier_lock_claim"] == "locked_claim"
    assert phone_listing_evidence({"product_name": "iPhone Air case"}) is None


def test_fallback_keeps_lot_description_and_identity():
    doc = catalog()
    lot = doc["products"][0]["lots"][0]
    lot.update(description="256GB carrier locked", model_number="A1234", asin="B012345678")
    doc["products"][0]["description"] = "Sibling unlocked"
    rows = inventory_from_ui_catalog(doc, now_epoch=1100)
    assert rows[0]["description"] == "256GB carrier locked"
    assert rows[0]["model_number"] == "A1234"
    assert rows[0]["asin"] == "B012345678"
    del lot["description"]
    assert "description" not in inventory_from_ui_catalog(doc, now_epoch=1100)[0]


def test_compact_lot_preserves_description_and_phone_evidence():
    from scripts.macbid_build_ui import compact_lot
    lot = compact_lot({"product_name": "Apple iPhone Air", "description": "256GB unlocked", "model_number": "A1234", "asin": "B012345678"})
    assert lot["description"] == "256GB unlocked"
    assert lot["model_number"] == "A1234"
    assert lot["phone_listing_evidence"]["storage_gb"] == 256
